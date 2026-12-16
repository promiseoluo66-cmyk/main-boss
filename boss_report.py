#!/usr/bin/env python3
import os, json, requests

OWNER = os.environ["REPO_OWNER"]
GH_PAT = os.environ["GH_PAT"]
PAYLOAD = json.loads(os.environ["PAYLOAD"])

with open("config.json") as f:
    CFG = json.load(f)

ISSUE = int(CFG["status_issue_number"])

body = f"""### Agent {PAYLOAD.get('agent_id')} — **{PAYLOAD.get('status')}**

- steps: **{PAYLOAD.get('steps_done')}/{PAYLOAD.get('steps_total')}**
- commit: `{PAYLOAD.get('head_sha', 'n/a')}`
- summary: {PAYLOAD.get('summary', '')}
- errors: {PAYLOAD.get('errors', [])}
- report: {PAYLOAD.get('report_url', '')}
"""

url = f"https://api.github.com/repos/{OWNER}/main-boss/issues/{ISSUE}/comments"
r = requests.post(
    url,
    headers={
        "Authorization": f"Bearer {GH_PAT}",
        "Accept": "application/vnd.github+json",
    },
    json={"body": body},
    timeout=30,
)
r.raise_for_status()
print(f"posted report comment to issue #{ISSUE}")
