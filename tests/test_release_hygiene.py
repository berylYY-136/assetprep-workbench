import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


class PublicReleaseHygieneTests(unittest.TestCase):
    def test_runtime_project_is_ignored(self):
        ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("workspace/project.json", ignore)

    def test_clean_example_workspace_is_available(self):
        self.assertTrue((ROOT / "examples" / "project.example.json").is_file())


if __name__ == "__main__":
    unittest.main()
