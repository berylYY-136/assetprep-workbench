import unittest
from pathlib import Path

from core import check, store


ROOT = Path(__file__).resolve().parent.parent


class GeneratedAssetRegistryTests(unittest.TestCase):
    def test_register_generated_asset_records_usage_and_asset(self):
        state = store.default_state()
        state["checklist"] = [{
            "id": "R-001", "name": "日光环境光", "qty": 1,
            "category": "HDRI/环境", "color": "暖黄", "material": "",
            "format": "hdr/exr", "note": "",
        }]
        state["generators"] = [{
            "id": "G-01", "name": "本地模型", "kind": "local",
            "model": "Example", "endpoint": "", "daily_limit": 0, "note": "",
        }]

        record, asset = check.record_generated_asset(
            state,
            "G-01",
            "R-001",
            "结果文件 01",
            result={"format": "hdr", "qty": 1, "path": "D:/assets/daylight.hdr"},
        )

        self.assertEqual(record["asset_id"], asset["id"])
        self.assertEqual(asset["req_id"], "R-001")
        self.assertEqual(asset["format"], "hdr")
        self.assertEqual(asset["path"], "D:/assets/daylight.hdr")
        self.assertIn("结果文件 01", record["note"])

    def test_interface_does_not_claim_to_run_model_inference(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("用模型生成并入库", html)
        self.assertIn("登记生成结果并入库", html)


if __name__ == "__main__":
    unittest.main()
