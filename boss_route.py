#!/usr/bin/env python3
import json
import os
import re
import sys
import uuid
import requests

OWNER = os.environ["REPO_OWNER"].strip()
GH_PAT = os.environ["GH_PAT"].strip()
TASK = os.environ.get("TASK", "").strip()
AGENT_ID = os.environ.get("AGENT_ID", "1").strip()
DRY_RUN = os.environ.get("DRY_RUN", "false").lower() == "true"
PROJECT_ID = os.environ.get("PROJECT_ID", "").strip()
REQUESTED_TASK_ID = os.environ.get("TASK_ID", "").strip()
MAX_TOKENS = os.environ.get("MAX_TOKENS", "").strip()
MAX_LLM_CALLS = os.environ.get("MAX_LLM_CALLS", "").strip()
TASK_TYPE = os.environ.get("TASK_TYPE", "small").strip() or "small"
WORKSPACE_PREFIX = os.environ.get("WORKSPACE_PREFIX", "projects").strip() or "projects"
CALLBACK_URL = os.environ.get("CALLBACK_URL", "").strip()
CONFIG_PATH = "config.json"


def load_config():
    with open(CONFIG_PATH, encoding="utf-8") as f:
        config = json.load(f)
    if not config.get("enabled", False):
        raise RuntimeError("Macro Agent is disabled in config.json")
    agents = config.get("agents")
    if not isinstance(agents, dict) or not agents:
        raise RuntimeError("config.json must define a non-empty agents mapping")
    return config, agents


def resolve_agent(agents, agent_id):
    repo_name = agents.get(agent_id)
    if not isinstance(repo_name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", repo_name):
        raise ValueError(f"agent_id {agent_id!r} is not mapped to a valid repository")
    return f"{OWNER}/{repo_name}"


def resolve_task_id(value):
    return validate_task_id(value) if value else str(uuid.uuid4())


def validate_project_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", value):
        raise ValueError("project_id must be 1-128 safe identifier characters")
    return value


def validate_task_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9-]{8,80}", value):
        raise ValueError("task_id must be 8-80 safe identifier characters")
    return value


def validate_positive_integer(value, name, default):
    raw = value if value else str(default)
    if not re.fullmatch(r"[1-9][0-9]{0,8}", raw):
        raise ValueError(f"{name} must be a positive integer")
    return str(int(raw))


def validate_callback_url(value):
    if not value:
        return ""
    from urllib.parse import urlparse
    parsed = urlparse(value)
    if parsed.scheme != "https" or parsed.hostname != "api.bilt.app" or parsed.username or parsed.password:
        raise ValueError("callback_url must use the approved https://api.bilt.app host without embedded credentials")
    return value


def write_outputs(task_id, project_id):
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as output:
            output.write(f"task_id={task_id}\n")
            output.write(f"project_id={project_id}\n")


def dispatch(repo, task_id, project_id, max_tokens="", max_llm_calls="",
             task_type="small", workspace_prefix="projects"):
    url = f"https://api.github.com/repos/{repo}/dispatches"
    client_payload = {
        "task": TASK,
        "task_id": task_id,
        "project_id": project_id,
        "callback_repo": f"{OWNER}/main-boss",
        "source_repo": repo,
        "agent_id": AGENT_ID,
    }
    # The worker currently consumes the two budget fields. Additional
    # metadata is forwarded for contract visibility but is not assumed to
    # alter worker behavior unless that worker explicitly supports it.
    if max_tokens:
        client_payload["max_tokens"] = max_tokens
    if max_llm_calls:
        client_payload["max_llm_calls"] = max_llm_calls
    client_payload["task_type"] = task_type
    client_payload["workspace_prefix"] = workspace_prefix

    response = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {GH_PAT}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        json={"event_type": "run_task", "client_payload": client_payload},
        timeout=30,
    )
    response.raise_for_status()
    return repo


def main():
    if not OWNER or not GH_PAT:
        raise RuntimeError("REPO_OWNER and GH_PAT are required")
    if not TASK:
        raise ValueError("task must not be empty")
    if len(TASK) > 10000:
        raise ValueError("task exceeds the 10,000-character limit")
    if TASK_TYPE not in {"small", "heavy"}:
        raise ValueError("task_type must be small or heavy")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}", WORKSPACE_PREFIX) or ".." in WORKSPACE_PREFIX:
        raise ValueError("workspace_prefix contains unsupported characters")
    validate_callback_url(CALLBACK_URL)
    max_tokens = validate_positive_integer(MAX_TOKENS, "max_tokens", 3000000)
    max_llm_calls = validate_positive_integer(MAX_LLM_CALLS, "max_llm_calls", 60)

    config, agents = load_config()
    if AGENT_ID not in agents:
        raise ValueError(f"unknown agent_id {AGENT_ID!r}; configured agents: {', '.join(agents)}")
    repo = resolve_agent(agents, AGENT_ID)
    task_id = resolve_task_id(REQUESTED_TASK_ID)
    project_id = validate_project_id(PROJECT_ID) if PROJECT_ID else task_id

    write_outputs(task_id, project_id)
    if DRY_RUN:
        print(json.dumps({
            "dry_run": True, "agent_id": AGENT_ID, "repository": repo,
            "task_id": task_id, "project_id": project_id, "task": TASK,
            "max_tokens": max_tokens, "max_llm_calls": max_llm_calls,
            "task_type": TASK_TYPE, "workspace_prefix": WORKSPACE_PREFIX,
        }))
        return
    dispatch(repo, task_id, project_id, max_tokens, max_llm_calls, TASK_TYPE, WORKSPACE_PREFIX)
    print(f"dispatched task {task_id} to {repo} in project {project_id}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"dispatch failed: {exc}", file=sys.stderr)
        sys.exit(1)
