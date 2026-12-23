#!/usr/bin/env python3
import base64
import json
import os
import re
import sys
import requests

OWNER = os.environ["REPO_OWNER"].strip()
GH_PAT = os.environ["GH_PAT"].strip()
PAYLOAD = json.loads(os.environ["PAYLOAD"])

with open("config.json", encoding="utf-8") as f:
    CFG = json.load(f)

ISSUE = int(CFG["status_issue_number"])
AGENTS = CFG.get("agents", {})


def report_details(payload):
    """Return nested compact details, falling back to the legacy flat contract."""
    details = payload.get("details", {})
    if not isinstance(details, dict):
        raise ValueError("report rejected: details must be an object")
    merged = dict(details)
    for key in ("head_sha", "report_url", "run_url", "artifact_name", "metrics", "workspace_backend", "report_id"):
        if key not in merged and key in payload:
            merged[key] = payload[key]
    return merged


def validate_payload(payload):
    details = report_details(payload)
    agent_id = str(payload.get("agent_id", "")).strip()
    expected_repo = AGENTS.get(agent_id)
    source_repo = str(payload.get("source_repo", "")).strip()
    if not expected_repo:
        raise ValueError(f"report rejected: unknown agent_id {agent_id!r}")
    expected_full_name = f"{OWNER}/{expected_repo}"
    if source_repo.lower() != expected_full_name.lower():
        raise ValueError(
            f"report rejected: source_repo {source_repo!r} does not match agent mapping {expected_full_name!r}"
        )
    task_id = str(payload.get("task_id", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9-]{8,80}", task_id):
        raise ValueError("report rejected: missing or invalid task_id")
    project_id = payload.get("project_id")
    if project_id is not None and (
        not isinstance(project_id, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", project_id)
    ):
        raise ValueError("report rejected: invalid project_id")
    workspace_backend = details.get("workspace_backend")
    if workspace_backend is not None:
        if not isinstance(workspace_backend, str) or workspace_backend not in {
            "cloudflare_r2", "backblaze_b2", "unavailable"
        }:
            raise ValueError("report rejected: unsupported workspace_backend")
        if not project_id:
            raise ValueError("report rejected: workspace_backend requires project_id")
    status = str(payload.get("status", "")).strip()
    if status not in {"completed", "blocked"}:
        raise ValueError(f"report rejected: invalid terminal status {status!r}")
    for field in ("steps_done", "steps_total"):
        if not isinstance(payload.get(field), int) or payload[field] < 0:
            raise ValueError(f"report rejected: {field} must be a non-negative integer")
    if payload["steps_done"] > payload["steps_total"]:
        raise ValueError("report rejected: steps_done cannot exceed steps_total")
    run_url = details.get("run_url")
    if run_url is not None:
        expected_run_url = (
            os.environ.get("GITHUB_SERVER_URL", "https://github.com").rstrip("/")
            + "/" + expected_full_name + "/actions/runs/"
        )
        if (
            not isinstance(run_url, str)
            or len(run_url) > 500
            or not run_url.startswith(expected_run_url)
            or not re.fullmatch(re.escape(expected_run_url) + r"[0-9]+", run_url)
        ):
            raise ValueError("report rejected: invalid run_url")
    artifact_name = details.get("artifact_name")
    if artifact_name is not None and (
        not isinstance(artifact_name, str)
        or not re.fullmatch(r"agent-observability-[0-9]+-[0-9]+", artifact_name)
    ):
        raise ValueError("report rejected: invalid artifact_name")
    metrics = details.get("metrics", {})
    if not isinstance(metrics, dict):
        raise ValueError("report rejected: metrics must be an object")
    for field in ("steps_failed", "llm_calls_used", "plan_version", "replan_count", "relay_count"):
        if field in metrics and (type(metrics[field]) is not int or metrics[field] < 0):
            raise ValueError(f"report rejected: metrics.{field} must be a non-negative integer")
    token_usage = metrics.get("token_usage", {})
    if token_usage is not None:
        if not isinstance(token_usage, dict):
            raise ValueError("report rejected: metrics.token_usage must be an object")
        for field in ("input", "output"):
            if field in token_usage and (type(token_usage[field]) is not int or token_usage[field] < 0):
                raise ValueError(f"report rejected: metrics.token_usage.{field} must be a non-negative integer")
    return agent_id, expected_full_name, task_id, status


def callback_report(payload):
    """Small, stable callback contract; excludes worker internals and credentials."""
    details = report_details(payload)
    metrics = details.get("metrics", {})
    if not isinstance(metrics, dict):
        metrics = {}
    token_usage = metrics.get("token_usage", {})
    if not isinstance(token_usage, dict):
        token_usage = {}
    head_sha = details.get("head_sha")
    if not isinstance(head_sha, str) or not re.fullmatch(r"[0-9a-fA-F]{7,40}", head_sha):
        head_sha = None
    return {
        "task_id": payload["task_id"],
        "status": payload["status"],
        "commit_sha": head_sha,
        "tokens_used": token_usage.get("input", 0) + token_usage.get("output", 0),
        "llm_calls_used": metrics.get("llm_calls_used", 0),
        "verification_summary": {
            "steps_done": payload["steps_done"],
            "steps_total": payload["steps_total"],
            "steps_failed": metrics.get("steps_failed", 0),
            "verification_status": metrics.get("verification_status", "n/a"),
            "coherence_status": metrics.get("coherence_status", "n/a"),
        },
        "summary": re.sub(r"[\r\n]+", " ", str(payload.get("summary", "")))[:2000],
    }


def encoded_callback_report(payload):
    raw = json.dumps(callback_report(payload), separators=(",", ":"), sort_keys=True).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def api_request(method, url, **kwargs):
    response = requests.request(
        method, url,
        headers={
            "Authorization": f"Bearer {GH_PAT}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        timeout=30,
        **kwargs,
    )
    response.raise_for_status()
    return response


def find_existing_comment(comments_url, marker):
    page = 1
    while True:
        response = api_request("GET", comments_url, params={"per_page": 100, "page": page})
        comments = response.json()
        for comment in comments:
            if marker in comment.get("body", ""):
                return comment["id"]
        if len(comments) < 100:
            return None
        page += 1


def main():
    if not OWNER or not GH_PAT:
        raise RuntimeError("REPO_OWNER and GH_PAT are required")
    agent_id, source_repo, task_id, status = validate_payload(PAYLOAD)
    details = report_details(PAYLOAD)
    marker = f"<!-- swarm-report:{agent_id}:{task_id} -->"
    summary = re.sub(r"[\r\n]+", " ", str(PAYLOAD.get("summary", "")))[:2000]
    errors = PAYLOAD.get("errors", [])
    if not isinstance(errors, list):
        errors = [str(errors)]
    errors_text = "; ".join(re.sub(r"[\r\n]+", " ", str(item))[:500] for item in errors[:10])[:3000]
    head_sha = str(details.get("head_sha", "n/a"))
    if not re.fullmatch(r"[0-9a-fA-F]{7,40}", head_sha):
        head_sha = "n/a"
    steps_done = PAYLOAD["steps_done"]
    steps_total = PAYLOAD["steps_total"]
    metrics = details.get("metrics", {})
    run_url = details.get("run_url")
    artifact_name = details.get("artifact_name")
    token_usage = metrics.get("token_usage", {})
    if not isinstance(token_usage, dict):
        token_usage = {}
    input_tokens = token_usage.get("input", 0)
    output_tokens = token_usage.get("output", 0)
    if type(input_tokens) is not int or input_tokens < 0:
        input_tokens = 0
    if type(output_tokens) is not int or output_tokens < 0:
        output_tokens = 0
    duration = metrics.get("total_duration_seconds", 0)
    if not isinstance(duration, (int, float)) or duration < 0:
        duration = 0
    run_line = f"- Actions run: {run_url}" if run_url else "- Actions run: unavailable"
    artifact_line = f"- Diagnostic artifact: `{artifact_name}` (download it from the Actions run)" if artifact_name else "- Diagnostic artifact: unavailable"
    metrics_line = (
        f"- metrics: duration **{duration:.1f}s**; LLM calls **{metrics.get('llm_calls_used', 0)}**; "
        f"tokens **{input_tokens + output_tokens}** (input {input_tokens}, output {output_tokens}); "
        f"replans **{metrics.get('replan_count', 0)}**; relays **{metrics.get('relay_count', 0)}**; "
        f"coherence **{metrics.get('coherence_status', 'n/a')}**; "
        f"E2E verification **{metrics.get('verification_status', 'n/a')}**"
    )
    machine_data = encoded_callback_report(PAYLOAD)
    body = f"""<!-- swarm-report:{agent_id}:{task_id} -->
<!-- swarm-report-data:{machine_data} -->
### Agent {agent_id} — **{status}**

- task: `{task_id}`
- project: `{PAYLOAD.get("project_id", "not supplied")}`
- workspace: `{details.get("workspace_backend", "legacy")}`
- source: `{source_repo}`
- steps: **{steps_done}/{steps_total}** (failed: {metrics.get("steps_failed", 0)})
- commit: `{head_sha}`
{run_line}
{artifact_line}
{metrics_line}
- summary: {summary}
- errors: {errors_text or "none"}
- repository: https://github.com/{source_repo}
"""
    comments_url = f"https://api.github.com/repos/{OWNER}/main-boss/issues/{ISSUE}/comments"
    existing_id = find_existing_comment(comments_url, marker)
    if existing_id:
        api_request("PATCH", f"https://api.github.com/repos/{OWNER}/main-boss/issues/comments/{existing_id}", json={"body": body})
        print(f"updated existing report for agent {agent_id}, task {task_id}")
    else:
        api_request("POST", comments_url, json={"body": body})
        print(f"posted report for agent {agent_id}, task {task_id}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"report rejected/failed: {exc}", file=sys.stderr)
        sys.exit(1)
