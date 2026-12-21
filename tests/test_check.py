import unittest

from core import check, store


class ChecklistAndCoverageTests(unittest.TestCase):
    def test_parses_table_and_free_form_lines(self):
        items = check.parse_checklist(
            "名称 | 数量 | 类别 | 颜色 | 材质 | 格式 | 备注\n"
            "办公椅 | 8 | 室内/家具 | 黑/灰 | 布料/金属 | blend/fbx | 可旋转\n"
            "绿植盆栽 4盆"
        )

        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["qty"], 8)
        self.assertEqual(items[0]["format"], "blend/fbx")
        self.assertEqual(items[1]["name"], "绿植盆栽")
        self.assertEqual(items[1]["qty"], 4)

    def test_coverage_requires_quantity_color_material_and_format(self):
        state = store.default_state()
        state["checklist"] = [{
            "id": "R-001", "name": "办公椅", "qty": 2,
            "category": "室内/家具", "color": "黑/灰",
            "material": "布料/金属", "format": "blend/fbx", "note": "",
        }]
        state["assets"] = [{
            "id": "A-0001", "name": "办公椅黑色布料金属", "qty": 1,
            "category": "室内/家具", "color": "黑", "material": "布料/金属",
            "format": "glb", "source": "测试", "req_id": "R-001",
        }]

        partial = check.check_project(state)["rows"][0]
        self.assertEqual(partial["status"], "partial")
        self.assertIn("数量不足：已有 1 / 需要 2", partial["issues"])
        self.assertTrue(any("缺少颜色" in issue for issue in partial["issues"]))
        self.assertTrue(any("格式不符合" in issue for issue in partial["issues"]))

        state["assets"].append({
            "id": "A-0002", "name": "办公椅灰色", "qty": 1,
            "category": "室内/家具", "color": "灰", "material": "金属",
            "format": "fbx", "source": "测试", "req_id": "R-001",
        })
        covered = check.check_project(state)["rows"][0]
        self.assertEqual(covered["status"], "covered")
        self.assertEqual(covered["issues"], [])


class QuotaTests(unittest.TestCase):
    def test_download_over_daily_limit_is_rejected_without_writing_record(self):
        state = store.default_state()
        state["accounts"] = [{
            "id": "ACC-01", "site": "素材站", "name": "账号A", "daily_limit": 2,
        }]

        check.record_download(state, {"account_id": "ACC-01", "item": "桌子", "qty": 2})
        with self.assertRaisesRegex(ValueError, "超出今日额度"):
            check.record_download(state, {"account_id": "ACC-01", "item": "椅子", "qty": 1})

        self.assertEqual(len(state["downloads"]), 1)


if __name__ == "__main__":
    unittest.main()
