import base64
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import Mock

import boss_callback


class CallbackDeliveryTests(unittest.TestCase):
    def report(self, status="completed"):
        return {
            "task_id": "bilt-task-123456",
            "status": status,
            "commit_sha": "a" * 40,
            "tokens_used": 300,
            "llm_calls_used": 4,
            "verification_summary": {
                "steps_done": 5,
                "steps_total": 5,
                "steps_failed": 0,
                "verification_status": "passed",
                "coherence_status": "passed",
            },
            "summary": "finished",
        }

    def comment(self, report):
        encoded = base64.urlsafe_b64encode(
            json.dumps(report, separators=(",", ":")).encode()
        ).decode().rstrip("=")
        return {
            "body": (
                f"<!-- swarm-report:1:{report['task_id']} -->\n"
                f"<!-- swarm-report-data:{encoded} -->"
            )
        }

    def test_reads_only_matching_task_report(self):
        report = self.report()
        comments = [self.comment(report)]
        self.assertEqual(boss_callback.find_report(comments, report["task_id"]), report)
        self.assertIsNone(boss_callback.find_report(comments, "another-task-123"))

    def test_does_not_accept_failed_status_as_worker_report(self):
        report = self.report(status="failed")
        with self.assertRaisesRegex(ValueError, "terminal task"):
            boss_callback.find_report([self.comment(report)], report["task_id"])

    def test_requires_machine_payload_for_matching_comment(self):
        body = "<!-- swarm-report:1:bilt-task-123456 -->\n### Agent 1 — completed"
        with self.assertRaisesRegex(ValueError, "machine-readable"):
            boss_callback.decode_report(body, "bilt-task-123456")

    def test_rejects_non_https_remote_callback(self):
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            boss_callback.validate_callback_url("http://callback.example/hook")

    def test_rejects_unapproved_https_callback_host(self):
        with self.assertRaisesRegex(ValueError, "api.bilt.app"):
            boss_callback.validate_callback_url("https://attacker.example/hook")

    def test_posts_to_mock_callback_server_with_auth_and_idempotency(self):
        received = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                received["path"] = self.path
                received["authorization"] = self.headers.get("Authorization")
                received["idempotency"] = self.headers.get("Idempotency-Key")
                received["task_id_header"] = self.headers.get("X-Bilt-Task-Id")
                length = int(self.headers.get("Content-Length", "0"))
                received["body"] = json.loads(self.rfile.read(length))
                self.send_response(204)
                self.end_headers()

            def log_message(self, *_args):
                return

        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/callbacks/tasks"
            report = self.report()
            boss_callback.deliver_callback(url, "test-secret", report)
            self.assertEqual(received["authorization"], "Bearer test-secret")
            self.assertEqual(received["idempotency"], "bilt-task:bilt-task-123456:completed")
            self.assertEqual(received["task_id_header"], "bilt-task-123456")
            self.assertEqual(received["body"], report)
        finally:
            server.shutdown()
            thread.join(timeout=2)
            server.server_close()

    def test_requires_callback_secret(self):
        with self.assertRaisesRegex(ValueError, "BILT_CALLBACK_SECRET"):
            boss_callback.deliver_callback(
                "https://api.bilt.app/hook", "", self.report(), session=Mock()
            )


if __name__ == "__main__":
    unittest.main()
