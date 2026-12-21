import copy
import os
import tempfile
import threading
import unittest
from pathlib import Path

from core import store


class ProjectStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.original_ws = store.WS
        self.original_state_file = store.STATE_FILE
        store.WS = Path(self.tmp.name)
        store.STATE_FILE = store.WS / "project.json"

    def tearDown(self):
        store.WS = self.original_ws
        store.STATE_FILE = self.original_state_file
        self.tmp.cleanup()

    def test_concurrent_updates_preserve_both_changes(self):
        store.save(store.default_state())
        first_loaded = threading.Event()
        release_first = threading.Event()

        def rename_project(state):
            first_loaded.set()
            release_first.wait(timeout=2)
            state["project"] = "公开资产库"

        def add_account(state):
            state["accounts"].append({"id": "ACC-01", "site": "example"})

        first = threading.Thread(target=lambda: store.update(rename_project))
        first.start()
        self.assertTrue(first_loaded.wait(timeout=2))
        second = threading.Thread(target=lambda: store.update(add_account))
        second.start()
        second.join(timeout=2)
        release_first.set()
        first.join(timeout=2)

        saved = store.load()
        self.assertEqual(saved["project"], "公开资产库")
        self.assertEqual(saved["accounts"], [{"id": "ACC-01", "site": "example"}])

    def test_failed_replace_keeps_previous_project_readable(self):
        original = store.default_state()
        original["project"] = "保留我"
        store.save(copy.deepcopy(original))

        real_replace = os.replace
        try:
            os.replace = lambda *_: (_ for _ in ()).throw(OSError("disk error"))
            with self.assertRaises(OSError):
                changed = copy.deepcopy(original)
                changed["project"] = "不要写入"
                store.save(changed)
        finally:
            os.replace = real_replace

        self.assertEqual(store.load()["project"], "保留我")


if __name__ == "__main__":
    unittest.main()
