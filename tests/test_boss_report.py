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
            "workspace_backend": "cloudflare_r2",
            "status": "completed",
            "steps_done": 2,
            "steps_total": 2,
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
        }

    def test_accepts_enriched_report_contract(self):
        agent, source, task, status = boss_report.validate_payload(self.payload())
        self.assertEqual((agent, source, task, status), (
            "1", "promiseoluo66-cmyk/sub-agent-1", "task-12345678", "completed"
        ))

    def test_keeps_legacy_report_without_optional_observability_fields(self):
        payload = self.payload()
        payload.pop("run_url")
        payload.pop("artifact_name")
        payload.pop("metrics")
        self.assertEqual(boss_report.validate_payload(payload)[0], "1")

    def test_rejects_untrusted_run_url(self):
        payload = self.payload()
        payload["run_url"] = "https://attacker.example/fake/actions/runs/123"
        with self.assertRaisesRegex(ValueError, "run_url"):
            boss_report.validate_payload(payload)

    def test_rejects_invalid_artifact_name(self):
        payload = self.payload()
        payload["artifact_name"] = "../../secrets"
        with self.assertRaisesRegex(ValueError, "artifact_name"):
            boss_report.validate_payload(payload)

    def test_rejects_invalid_project_id(self):
        payload = self.payload()
        payload["project_id"] = "../other-project"
        with self.assertRaisesRegex(ValueError, "project_id"):
            boss_report.validate_payload(payload)

    def test_rejects_malformed_workspace_backend(self):
        payload = self.payload()
        payload["workspace_backend"] = {"unexpected": "object"}
        with self.assertRaisesRegex(ValueError, "workspace_backend"):
            boss_report.validate_payload(payload)

    def test_workspace_backend_requires_project_id(self):
        payload = self.payload()
        payload.pop("project_id")
        with self.assertRaisesRegex(ValueError, "requires project_id"):
            boss_report.validate_payload(payload)

    def test_accepts_workspace_unavailable_diagnostic(self):
        payload = self.payload()
        payload["workspace_backend"] = "unavailable"
        self.assertEqual(boss_report.validate_payload(payload)[0], "1")

    def test_accepts_legacy_report_without_workspace_fields(self):
        payload = self.payload()
        payload.pop("project_id")
        payload.pop("workspace_backend")
        self.assertEqual(boss_report.validate_payload(payload)[0], "1")

    def test_rejects_negative_metrics(self):
        payload = self.payload()
        payload["metrics"]["llm_calls_used"] = -1
        with self.assertRaisesRegex(ValueError, "llm_calls_used"):
            boss_report.validate_payload(payload)


if __name__ == "__main__":
    unittest.main()
