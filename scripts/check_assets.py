# -*- coding: utf-8 -*-
"""独立命令行检查脚本（不启动网页也能跑）。

用法：
    python scripts/check_assets.py 清单.txt
    python scripts/check_assets.py 清单.txt 资产库.csv --out 缺漏清单.csv

清单.txt：与工作台粘贴格式一致（名称 | 数量 | 类别 | 颜色 | 材质 | 格式 | 备注）。
资产库.csv：工作台「02 资产库 → 导出资产库 CSV」导出的文件（可选）。
"""
import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import check  # noqa: E402


def load_assets_csv(path):
    assets = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(csv.DictReader(f)):
            assets.append({
                "id": row.get("资产编号") or "A-%04d" % (i + 1),
                "name": row.get("资产名称") or "",
                "category": row.get("类别") or "其他",
                "color": row.get("颜色") or "",
                "material": row.get("材质") or "",
                "format": (row.get("格式") or "other").lower(),
                "qty": check.parse_int(row.get("数量"), 1),
                "source": row.get("来源") or "",
                "req_id": row.get("归属需求编号") or "",
                "path": row.get("路径/备注") or "",
            })
    return assets


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("checklist")
    ap.add_argument("assets", nargs="?")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    text = Path(args.checklist).read_text(encoding="utf-8-sig")
    state = {"checklist": [], "assets": [], "accounts": [], "downloads": [], "generators": [], "gens": []}
    check.import_checklist(state, text)
    state["assets"] = load_assets_csv(args.assets) if args.assets else []
    # 若资产表只有「归属需求」名称，按名称补绑定
    name_map = {r["name"]: r["id"] for r in state["checklist"]}
    if args.assets:
        with open(args.assets, "r", encoding="utf-8-sig", newline="") as f:
            for i, row in enumerate(csv.DictReader(f)):
                if not state["assets"][i]["req_id"] and row.get("归属需求") in name_map:
                    state["assets"][i]["req_id"] = name_map[row["归属需求"]]
    report = check.check_project(state)

    print("=" * 56)
    print("资产筹备覆盖检查  ·  %s" % report["date"])
    print("清单 %d 条，已覆盖 %d，部分 %d，缺漏 %d，覆盖率 %.1f%%" % (
        report["total"], report["covered"], report["partial"], report["missing"], report["coverage"] * 100))
    print("-" * 56)
    if report["colors"]:
        print("颜色覆盖：" + "  ".join("%s%s" % (c["name"], "✓" if c["covered"] else "✗") for c in report["colors"]))
    if report["materials"]:
        print("材质覆盖：" + "  ".join("%s%s" % (c["name"], "✓" if c["covered"] else "✗") for c in report["materials"]))
    print("-" * 56)
    for r in report["rows"]:
        q = r["req"]
        mark = {"covered": "[已覆盖]", "partial": "[部分  ]", "missing": "[缺漏  ]"}[r["status"]]
        print("%s %s（%d/%d）  %s" % (mark, q["name"], r["linked_qty"], r["need_qty"],
                                      "；".join(r["issues"]) if r["issues"] else "OK"))
    bad = [x for x in report["formats_used"].items() if x[0] in ("obj", "sbsar", "abc", "other")]
    if bad:
        print("-" * 56)
        print("格式提醒：" + "，".join("%s ×%d" % kv for kv in bad))

    out = args.out or ""
    if out:
        csv_text = check.export_csv(state, "missing")
        Path(out).write_text(csv_text, encoding="utf-8")
        print("\n已导出缺漏清单：%s" % out)


if __name__ == "__main__":
    main()