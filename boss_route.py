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


def validate_project_id(value):
    """Validate an opaque project identifier before using it as an R2 namespace."""
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", value):
        raise ValueError("project_id must be 1-128 safe identifier characters")
    return value


def dispatch(repo, task_id, project_id):
    url = f"https://api.github.com/repos/{repo}/dispatches"
    payload = {
        "event_type": "run_task",
        "client_payload": {
            "task": TASK,
            "task_id": task_id,
            "project_id": project_id,
            "callback_repo": f"{OWNER}/main-boss",
            "source_repo": repo,
            "agent_id": AGENT_ID,
        },
    }
    response = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {GH_PAT}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        json=payload,
        timeout=30,
    )
    response.raise_for_status()
    return repo


if __name__ == "__main__":
    try:
        if not OWNER or not GH_PAT:
            raise RuntimeError("REPO_OWNER and GH_PAT are required")
        if not TASK:
            raise ValueError("task must not be empty")
        if len(TASK) > 10000:
            raise ValueError("task exceeds the 10,000-character limit")
        config, agents = load_config()
        if AGENT_ID not in agents:
            raise ValueError(f"unknown agent_id {AGENT_ID!r}; configured agents: {', '.join(agents)}")
        repo = resolve_agent(agents, AGENT_ID)
        task_id = str(uuid.uuid4())
        project_id = validate_project_id(PROJECT_ID) if PROJECT_ID else task_id
        if DRY_RUN:
            print(json.dumps({
                "dry_run": True,
                "agent_id": AGENT_ID,
                "repository": repo,
                "task_id": task_id,
                "project_id": project_id,
                "task": TASK,
            }))
            sys.exit(0)
        dispatch(repo, task_id, project_id)
        print(f"dispatched task {task_id} to {repo} in project {project_id}")
    except Exception as exc:
        print(f"dispatch failed: {exc}", file=sys.stderr)
        sys.exit(1)
