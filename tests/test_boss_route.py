import os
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

    @patch("boss_route.requests.post")
    def test_dispatch_includes_project_id_in_worker_payload(self, post):
        response = Mock()
        post.return_value = response
        boss_route.dispatch("example/sub-agent-1", "task-123", "project-123")
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["client_payload"]["project_id"], "project-123")
        response.raise_for_status.assert_called_once_with()

    def test_rejects_path_traversal_and_invalid_ids(self):
        for value in ("../other", "/absolute", "has space", "", "a" * 129):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    boss_route.validate_project_id(value)


if __name__ == "__main__":
    unittest.main()
