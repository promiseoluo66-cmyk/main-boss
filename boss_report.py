#!/usr/bin/env python3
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


def validate_payload(payload):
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
    status = str(payload.get("status", "")).strip()
    if status not in {"completed", "blocked"}:
        raise ValueError(f"report rejected: invalid terminal status {status!r}")
    for field in ("steps_done", "steps_total"):
        if not isinstance(payload.get(field), int) or payload[field] < 0:
            raise ValueError(f"report rejected: {field} must be a non-negative integer")
    if payload["steps_done"] > payload["steps_total"]:
        raise ValueError("report rejected: steps_done cannot exceed steps_total")
    return agent_id, expected_full_name, task_id, status


def api_request(method, url, **kwargs):
    response = requests.request(
        method,
        url,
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
    marker = f"<!-- swarm-report:{agent_id}:{task_id} -->"
    summary = str(PAYLOAD.get("summary", ""))[:2000]
    errors = PAYLOAD.get("errors", [])
    if not isinstance(errors, list):
        errors = [str(errors)]
    errors_text = "; ".join(str(item)[:500] for item in errors[:10])[:3000]
    head_sha = str(PAYLOAD.get("head_sha", "n/a"))
    if not re.fullmatch(r"[0-9a-fA-F]{7,40}", head_sha):
        head_sha = "n/a"
    steps_done = PAYLOAD["steps_done"]
    steps_total = PAYLOAD["steps_total"]
    body = f"""{marker}
### Agent {agent_id} — **{status}**

- task: `{task_id}`
- source: `{source_repo}`
- steps: **{steps_done}/{steps_total}**
- commit: `{head_sha}`
- summary: {summary}
- errors: {errors_text or "none"}
- report: https://github.com/{source_repo}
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
