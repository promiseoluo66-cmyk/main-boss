import os
import re
import unittest
from unittest.mock import patch, Mock

with patch.dict(os.environ, {
    "REPO_OWNER": "example",
    "GH_PAT": "test-token",
    "TASK": "test task",
    "PROJECT_ID": "",
}):
    import boss_route


class ProjectIdRoutingTests(unittest.TestCase):
    def test_accepts_safe_opaque_project_ids(self):
        self.assertEqual(boss_route.validate_project_id("project-123"), "project-123")
        self.assertEqual(boss_route.validate_project_id("a" * 128), "a" * 128)

    def test_supplied_task_id_is_preserved(self):
        self.assertEqual(boss_route.resolve_task_id("bilt-task-123456"), "bilt-task-123456")

    def test_legacy_dispatch_without_task_id_generates_uuid(self):
        generated = boss_route.resolve_task_id("")
        self.assertRegex(generated, r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")

    @patch("boss_route.requests.post")
    def test_legacy_dispatch_keeps_original_worker_payload_fields(self, post):
        response = Mock()
        post.return_value = response
        boss_route.dispatch("example/sub-agent-1", "task-123", "project-123")
        payload = post.call_args.kwargs["json"]["client_payload"]
        self.assertEqual(payload["task"], "test task")
        self.assertEqual(payload["task_id"], "task-123")
        self.assertEqual(payload["project_id"], "project-123")
        self.assertEqual(payload["agent_id"], "1")
        response.raise_for_status.assert_called_once_with()

    @patch("boss_route.requests.post")
    def test_dispatch_forwards_budgets_and_optional_metadata(self, post):
        post.return_value = Mock()
        boss_route.dispatch(
            "example/sub-agent-1", "task-123", "project-123",
            max_tokens="900000", max_llm_calls="20",
            task_type="heavy", workspace_prefix="projects/bilt",
        )
        payload = post.call_args.kwargs["json"]["client_payload"]
        self.assertEqual(payload["max_tokens"], "900000")
        self.assertEqual(payload["max_llm_calls"], "20")
        self.assertEqual(payload["task_type"], "heavy")
        self.assertEqual(payload["workspace_prefix"], "projects/bilt")

    def test_rejects_path_traversal_and_invalid_ids(self):
        for value in ("../other", "/absolute", "has space", "", "a" * 129):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    boss_route.validate_project_id(value)

    def test_rejects_invalid_supplied_task_id(self):
        with self.assertRaises(ValueError):
            boss_route.resolve_task_id("../untrusted")


if __name__ == "__main__":
    unittest.main()
