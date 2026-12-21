import json
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import app
from core import store


class AssetPrepHttpWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.original_ws = store.WS
        self.original_state_file = store.STATE_FILE
        store.WS = Path(self.tmp.name)
        store.STATE_FILE = store.WS / "project.json"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_port

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        store.WS = self.original_ws
        store.STATE_FILE = self.original_state_file
        self.tmp.cleanup()

    def request(self, path, body=None):
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            self.base + path, data=data,
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            raw = response.read().decode("utf-8-sig")
            if response.headers.get_content_type() == "application/json":
                return json.loads(raw)
            return raw

    def test_import_register_generated_result_cover_and_export(self):
        health = self.request("/api/health")
        self.assertEqual(health["server"], "AssetPrep/1.1")

        imported = self.request("/api/checklist", {
            "action": "import", "replace": True,
            "text": "办公桌 | 2 | 室内/家具 | 木色 | 木质 | glb | 验收",
        })
        req = imported["state"]["checklist"][0]

        registered = self.request("/api/generator", {
            "action": "new", "name": "本地验收后端", "kind": "local",
            "model": "demo", "daily_limit": 0,
        })
        generated = self.request("/api/generate", {
            "action": "generate", "provider_id": registered["generator"]["id"],
            "req_id": req["id"], "note": "smoke",
            "result": {"name": "办公桌-验收", "format": "glb", "qty": 2,
                       "path": "D:/Assets/desk.glb", "color": "木色", "material": "木质"},
        })
        self.assertEqual(generated["asset"]["format"], "glb")
        self.assertEqual(generated["asset"]["qty"], 2)
        self.assertTrue(generated["asset"]["path"].endswith("desk.glb"))

        state = self.request("/api/state")
        self.assertEqual(state["report"]["covered"], 1)
        exported = self.request("/api/export?kind=assets")
        self.assertIn("办公桌-验收", exported)


if __name__ == "__main__":
    unittest.main()
