# -*- coding: utf-8 -*-
"""可选：在 Blender 里批量检查 .blend 资产的颜色与材质覆盖（需要已安装 Blender）。

用法（终端）：
    blender --background --python scripts/blender_inspect.py -- "D:\\Assets" "D:\\assets_report.csv"

说明：
- 逐个打开 .blend，统计对象数、材质名、是否有图片贴图、主色（diffuse_color）。
- 输出 CSV 供人工对照清单；工作台当前按标签/命名检查，不直接依赖本脚本。
- 本脚本只读打开文件，不会修改或保存你的 .blend。
"""
import bpy
import csv
import os
import sys
from pathlib import Path

argv = sys.argv
args = argv[argv.index("--") + 1:] if "--" in argv else []
if len(args) < 2:
    print("用法：blender --background --python scripts/blender_inspect.py -- <资产目录> <输出CSV>")
    sys.exit(1)

root = Path(args[0])
out_csv = Path(args[1])
rows = []

for cur, dirs, files in os.walk(root):
    dirs[:] = [d for d in dirs if not d.startswith(".")]
    for fn in files:
        if not fn.lower().endswith(".blend"):
            continue
        path = Path(cur, fn)
        try:
            bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)
        except Exception as e:
            rows.append({"file": str(path), "objects": 0, "materials": "", "image_textures": 0,
                         "main_color": "", "error": str(e)})
            continue
        objs = [o for o in bpy.data.objects if o.type in ("MESH", "CURVE", "SURFACE", "FONT", "META")]
        mats = sorted({m.name for m in bpy.data.materials})
        tex = 0
        color = ""
        for m in bpy.data.materials:
            if m.use_nodes and m.node_tree:
                for n in m.node_tree.nodes:
                    if n.type == "TEX_IMAGE":
                        tex += 1
            if not color and hasattr(m, "diffuse_color"):
                r, g, b = [round(x, 2) for x in m.diffuse_color[:3]]
                color = "rgb(%s,%s,%s)" % (r, g, b)
        rows.append({"file": str(path), "objects": len(objs), "materials": " / ".join(mats),
                     "image_textures": tex, "main_color": color, "error": ""})

out_csv.parent.mkdir(parents=True, exist_ok=True)
with open(out_csv, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["file", "objects", "materials", "image_textures", "main_color", "error"])
    w.writeheader()
    w.writerows(rows)
print("已检查 %d 个 blend 文件，报告：%s" % (len(rows), out_csv))