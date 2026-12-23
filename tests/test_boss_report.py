import base64
import json
import os
import unittest
from unittest.mock import patch

with patch.dict(os.environ, {
    "REPO_OWNER": "promiseoluo66-cmyk",
    "GH_PAT": "test-token",
    "PAYLOAD": "{}",
}):
    import boss_report


class BossReportObservabilityTests(unittest.TestCase):
    def payload(self):
        return {
            "agent_id": "1",
            "task_id": "task-12345678",
            "source_repo": "promiseoluo66-cmyk/sub-agent-1",
            "project_id": "project-123",
            "status": "completed",
            "steps_done": 2,
            "steps_total": 2,
            "summary": "all done",
            "errors": [],
            "details": {
                "workspace_backend": "backblaze_b2",
                "head_sha": "a" * 40,
                "run_url": "https://github.com/promiseoluo66-cmyk/sub-agent-1/actions/runs/12345",
                "artifact_name": "agent-observability-12345-1",
                "metrics": {
                    "steps_failed": 0,
                    "llm_calls_used": 4,
                    "plan_version": 1,
                    "replan_count": 0,
                    "relay_count": 2,
                    "token_usage": {"input": 100, "output": 200},
                },
            },
        }

    def test_accepts_compact_ten_property_b2_report(self):
        payload = self.payload()
        self.assertEqual(len(payload), 10)
        agent, source, task, status = boss_report.validate_payload(payload)
        self.assertEqual((agent, source, task, status), (
            "1", "promiseoluo66-cmyk/sub-agent-1", "task-12345678", "completed"
        ))

    def test_keeps_legacy_flat_report_contract(self):
        payload = self.payload()
        details = payload.pop("details")
        payload.update({key: details[key] for key in (
            "workspace_backend", "head_sha", "run_url", "artifact_name", "metrics"
        )})
        self.assertEqual(boss_report.validate_payload(payload)[0], "1")

    def test_rejects_untrusted_nested_run_url(self):
        payload = self.payload()
        payload["details"]["run_url"] = "https://attacker.example/fake/actions/runs/123"
        with self.assertRaisesRegex(ValueError, "run_url"):
            boss_report.validate_payload(payload)

    def test_rejects_invalid_nested_artifact_name(self):
        payload = self.payload()
        payload["details"]["artifact_name"] = "../../secrets"
        with self.assertRaisesRegex(ValueError, "artifact_name"):
            boss_report.validate_payload(payload)

    def test_rejects_invalid_project_id(self):
        payload = self.payload()
        payload["project_id"] = "../other-project"
        with self.assertRaisesRegex(ValueError, "project_id"):
            boss_report.validate_payload(payload)

    def test_rejects_malformed_details_and_workspace_backend(self):
        payload = self.payload()
        payload["details"] = "unexpected"
        with self.assertRaisesRegex(ValueError, "details"):
            boss_report.validate_payload(payload)
        payload = self.payload()
        payload["details"]["workspace_backend"] = {"unexpected": "object"}
        with self.assertRaisesRegex(ValueError, "workspace_backend"):
            boss_report.validate_payload(payload)

    def test_workspace_backend_requires_project_id(self):
        payload = self.payload()
        payload.pop("project_id")
        with self.assertRaisesRegex(ValueError, "requires project_id"):
            boss_report.validate_payload(payload)

    def test_accepts_legacy_workspace_backends(self):
        for backend in ("cloudflare_r2", "unavailable"):
            with self.subTest(backend=backend):
                payload = self.payload()
                payload["details"]["workspace_backend"] = backend
                self.assertEqual(boss_report.validate_payload(payload)[0], "1")

    def test_accepts_legacy_report_without_workspace_fields(self):
        payload = self.payload()
        payload.pop("project_id")
        payload["details"].pop("workspace_backend")
        self.assertEqual(boss_report.validate_payload(payload)[0], "1")

    def test_embeds_minimal_callback_payload_without_secrets(self):
        payload = self.payload()
        callback = boss_report.callback_report(payload)
        self.assertEqual(callback["task_id"], "task-12345678")
        self.assertEqual(callback["status"], "completed")
        self.assertEqual(callback["commit_sha"], "a" * 40)
        self.assertEqual(callback["tokens_used"], 300)
        self.assertEqual(callback["verification_summary"]["steps_done"], 2)
        self.assertNotIn("callback_secret", callback)
        encoded = boss_report.encoded_callback_report(payload)
        decoded = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        self.assertEqual(decoded, callback)

    def test_rejects_negative_nested_metrics(self):
        payload = self.payload()
        payload["details"]["metrics"]["llm_calls_used"] = -1
        with self.assertRaisesRegex(ValueError, "llm_calls_used"):
            boss_report.validate_payload(payload)


if __name__ == "__main__":
    unittest.main()
