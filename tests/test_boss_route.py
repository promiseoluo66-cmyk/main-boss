import os
import unittest
from unittest.mock import patch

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

    def test_rejects_path_traversal_and_invalid_ids(self):
        for value in ("../other", "/absolute", "has space", "", "a" * 129):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    boss_route.validate_project_id(value)


if __name__ == "__main__":
    unittest.main()
