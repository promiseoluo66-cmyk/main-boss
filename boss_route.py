#!/usr/bin/env python3
import os, json, sys, requests

OWNER = os.environ["REPO_OWNER"]
GH_PAT = os.environ["GH_PAT"]
TASK = os.environ["TASK"]
AGENT_ID = os.environ.get("AGENT_ID", "1").strip()
DRY_RUN = os.environ.get("DRY_RUN", "false").lower() == "true"

def dispatch(agent_id: str):
    repo = f"{OWNER}/sub-agent-{agent_id}"
    url = f"https://api.github.com/repos/{repo}/dispatches"
    payload = {
        "event_type": "run_task",
        "client_payload": {
            "task": TASK,
            "callback_repo": f"{OWNER}/main-boss",
            "agent_id": agent_id,
        },
    }
    r = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {GH_PAT}",
            "Accept": "application/vnd.github+json",
        },
        json=payload,
        timeout=30,
    )
    r.raise_for_status()
    return repo

if __name__ == "__main__":
    if AGENT_ID not in {"1", "2", "3"}:
        print(f"invalid agent_id: {AGENT_ID}", file=sys.stderr)
        sys.exit(1)
    if DRY_RUN:
        print(json.dumps({"dry_run": True, "agent_id": AGENT_ID, "task": TASK}))
        sys.exit(0)
    repo = dispatch(AGENT_ID)
    print(f"dispatched run_task to {repo}")
