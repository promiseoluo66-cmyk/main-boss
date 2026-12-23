#!/usr/bin/env python3
"""Deliver verified completed/blocked worker reports to a Bilt callback endpoint."""
import base64
import json
import os
import re
import sys
import time
from urllib.parse import urlparse

import requests


def validate_callback_url(value):
    parsed = urlparse(value)
    local_http = parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost"}
    approved_https = parsed.scheme == "https" and parsed.hostname == "api.bilt.app"
    if not parsed.netloc or parsed.username or parsed.password or not (approved_https or local_http):
        raise ValueError("callback URL must use HTTPS on api.bilt.app (HTTP is allowed only for localhost tests)")
    return value


def decode_report(comment_body, task_id):
    marker = f"<!-- swarm-report:1:{task_id} -->"
    if marker not in comment_body:
        return None
    match = re.search(r"<!-- swarm-report-data:([A-Za-z0-9_=-]+) -->", comment_body)
    if not match:
        raise ValueError("matching Issue #1 report is missing its machine-readable payload")
    encoded = match.group(1)
    encoded += "=" * (-len(encoded) % 4)
    report = json.loads(base64.urlsafe_b64decode(encoded.encode("ascii")))
    if report.get("task_id") != task_id or report.get("status") not in {"completed", "blocked"}:
        raise ValueError("Issue #1 report does not match the requested terminal task")
    return report


def find_report(comments, task_id):
    for comment in comments:
        body = comment.get("body", "")
        if isinstance(body, str):
            report = decode_report(body, task_id)
            if report is not None:
                return report
    return None


def get_report(owner, issue, task_id, token, session=requests):
    url = f"https://api.github.com/repos/{owner}/main-boss/issues/{issue}/comments"
    page = 1
    while True:
        response = session.get(
            url,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28"},
            params={"per_page": 100, "page": page},
            timeout=30,
        )
        response.raise_for_status()
        comments = response.json()
        report = find_report(comments, task_id)
        if report:
            return report
        if len(comments) < 100:
            return None
        page += 1


def deliver_callback(url, secret, report, session=requests):
    validate_callback_url(url)
    if not secret:
        raise ValueError("BILT_CALLBACK_SECRET is required when callback_url is configured")
    response = session.post(
        url,
        headers={
            "Authorization": f"Bearer {secret}",
            "Content-Type": "application/json",
            "X-Bilt-Task-Id": report["task_id"],
            "Idempotency-Key": f"bilt-task:{report['task_id']}:{report['status']}",
        },
        json=report,
        timeout=20,
    )
    response.raise_for_status()
    return response


def wait_and_deliver(owner, issue, task_id, token, callback_url, callback_secret,
                     timeout_seconds=5100, poll_seconds=30, session=requests, clock=time.monotonic,
                     sleeper=time.sleep):
    validate_callback_url(callback_url)
    deadline = clock() + timeout_seconds
    while clock() < deadline:
        report = get_report(owner, issue, task_id, token, session=session)
        if report:
            return deliver_callback(callback_url, callback_secret, report, session=session)
        sleeper(min(poll_seconds, max(0, deadline - clock())))
    raise TimeoutError(
        "No completed/blocked worker report arrived before the callback polling deadline; "
        "no failed status was inferred or sent."
    )


def main():
    callback_url = os.environ.get("CALLBACK_URL", "").strip()
    if not callback_url:
        return
    owner = os.environ["REPO_OWNER"].strip()
    token = os.environ["GH_PAT"].strip()
    secret = os.environ.get("BILT_CALLBACK_SECRET", "")
    if not secret:
        raise ValueError("BILT_CALLBACK_SECRET is required when callback_url is configured")
    task_id = os.environ["TASK_ID"].strip()
    with open("config.json", encoding="utf-8") as config_file:
        issue = int(json.load(config_file)["status_issue_number"])
    wait_and_deliver(owner, issue, task_id, token, callback_url, secret)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"callback delivery failed: {exc}", file=sys.stderr)
        sys.exit(1)
