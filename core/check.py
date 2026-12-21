# -*- coding: utf-8 -*-
"""AssetPrep domain logic: checklist parsing, tag coverage check, quotas, reports."""
import csv
import io
import os
import re
import time
from pathlib import Path

from . import store

CATEGORIES = [
    "建筑", "道路/地面", "植被", "室内/家具", "设备/器械", "载具",
    "人物", "道具", "特效", "贴图/材质", "HDRI/环境", "其他",
]

FORMATS_3D = ["blend", "fbx", "glb", "gltf", "usd", "usdz", "obj", "zip"]
DEFAULT_FORMAT_ALLOW = {
    "特效": ["blend", "abc", "mp4", "mov", "zip"],
    "贴图/材质": ["png", "jpg", "jpeg", "tga", "exr", "sbsar", "zip", "blend"],
    "HDRI/环境": ["hdr", "exr", "png"],
    "_": FORMATS_3D,
}
ALL_FORMATS = ["blend", "fbx", "glb", "gltf", "usd", "usdz", "obj", "abc",
               "hdr", "exr", "png", "jpg", "jpeg", "tga", "psd", "sbsar",
               "mp4", "mov", "zip", "other"]

FORMAT_ROWS = [
    {"format": "blend", "kind": "工程源文件", "Blender": "原生", "UE5": "导出 FBX/glTF 后使用",
     "Unity": "导出 FBX 后使用", "Godot": "用 Blender 导出 glb 后导入"},
    {"format": "fbx", "kind": "模型/动画", "Blender": "可导入", "UE5": "原生", "Unity": "原生",
     "Godot": "可导入"},
    {"format": "glb / gltf", "kind": "模型/动画", "Blender": "原生", "UE5": "可导入（新版支持较好）",
     "Unity": "需插件转换", "Godot": "原生"},
    {"format": "usd / usdz", "kind": "场景/模型", "Blender": "可导入", "UE5": "支持 USD",
     "Unity": "需插件", "Godot": "不直接支持"},
    {"format": "obj", "kind": "静态模型", "Blender": "可导入（材质弱）", "UE5": "可导入（材质需重配）",
     "Unity": "可导入（材质弱）", "Godot": "可导入（材质弱）"},
    {"format": "abc", "kind": "动画缓存/特效", "Blender": "可导入", "UE5": "需额外处理",
     "Unity": "不支持", "Godot": "不支持"},
    {"format": "exr / hdr", "kind": "环境/贴图", "Blender": "原生", "UE5": "可导入",
     "Unity": "需转换", "Godot": "需转换"},
    {"format": "png / jpg / tga", "kind": "贴图", "Blender": "原生", "UE5": "原生",
     "Unity": "原生", "Godot": "原生"},
    {"format": "sbsar", "kind": "程序化材质", "Blender": "不直接读取", "UE5": "需转贴图",
     "Unity": "需转贴图", "Godot": "需转贴图"},
    {"format": "mp4 / mov", "kind": "特效参考/视频", "Blender": "可作参考", "UE5": "可作媒体源",
     "Unity": "可作视频", "Godot": "可作视频"},
]

# order matters: more specific keywords first
CATEGORY_WORDS = [
    ("HDRI/环境", ["hdri", "hdr", "全景", "天空", "环境贴图", "环境"]),
    ("贴图/材质", ["贴图", "材质", "纹理", "texture", "pbr", "material", "sbsar"]),
    ("特效", ["特效", "粒子", "烟雾", "火焰", "爆炸", "雾效", "光效", "水流", "喷泉", "vfx"]),
    ("植被", ["树", "草", "花", "灌木", "植物", "藤", "松", "柳", "盆栽", "芦苇", "竹", "叶"]),
    ("载具", ["车", "船", "飞机", "无人机", "卡车", "叉车", "公交", "自行车", "vehicle"]),
    ("人物", ["人物", "角色", "工人", "行人", "人群", "男", "女", "character"]),
    ("设备/器械", ["机器", "设备", "仪器", "机床", "水泵", "管道", "配电", "闸机", "服务器",
                "传感", "监控", "摄像", "消防", "安检", "终端", "机柜", "柜机"]),
    ("室内/家具", ["桌", "椅", "沙发", "床", "书架", "家具", "凳", "茶几", "货架", "衣柜", "橱柜"]),
    ("道路/地面", ["道路", "马路", "地面", "地板", "地砖", "沥青", "人行道", "路面", "台阶", "桥", "广场"]),
    ("建筑", ["建筑", "楼", "房", "墙", "门", "窗", "亭", "棚", "仓库", "工厂", "楼梯", "围栏", "栅栏"]),
    ("道具", ["箱", "桶", "指示牌", "标识", "工具", "安全帽", "灭火器", "零件", "货物", "托盘", "桶"]),
]

SAMPLE_CHECKLIST = """名称 | 数量 | 类别 | 颜色 | 材质 | 格式 | 备注
办公桌 | 6 | 室内/家具 | 木色/黑 | 木质/金属 | blend/fbx | 带桌腿，工位用
办公椅 | 8 | 室内/家具 | 黑/灰 | 布料/金属 | blend/fbx | 可旋转
文件柜 | 3 | 室内/家具 | 灰/白 | 金属 | blend | 三层抽屉
绿植盆栽 | 4 | 植被 | 绿/白 | 陶瓷/植物 | blend | 桌面与落地各两盆
车间设备机 | 2 | 设备/器械 | 灰/蓝 | 金属/塑料 | blend | 带操作面板
安全通道标识牌 | 6 | 道具 | 绿/白 | 塑料 | blend | 夜光效果可选
地砖 | 1 | 道路/地面 | 灰 | 石材 | blend | 可平铺纹理
日光环境光 | 1 | HDRI/环境 | 暖黄/蓝 | - | hdr/exr | 户外晴天
"""


def today():
    return time.strftime("%Y-%m-%d")


def _norm(v):
    return re.sub(r"\s+", "", str(v or "")).lower()


def split_tags(v):
    parts = re.split(r"[、,，/+;；\s]+", str(v or ""))
    out = []
    for p in parts:
        p = p.strip()
        if p and p not in ("-", "—", "无", "不限", "任意"):
            out.append(p)
    return out


def parse_int(v, default=1):
    if isinstance(v, (int, float)):
        try:
            return max(0, int(v))
        except Exception:
            return default
    m = re.search(r"\d+", str(v or ""))
    return int(m.group()) if m else default


def guess_category(name):
    low = str(name or "").lower()
    for cat, words in CATEGORY_WORDS:
        for w in words:
            if w in low:
                return cat
    return "其他"


def guess_color_material(name):
    low = str(name or "").lower()
    colors = []
    for c in ["红", "橙", "黄", "绿", "青", "蓝", "紫", "粉", "白", "灰", "黑", "木色"]:
        if c in low:
            colors.append(c)
    mats = []
    for m in ["木质", "木", "金属", "钢", "铁", "铝", "玻璃", "塑料", "布料", "皮革",
              "混凝土", "水泥", "石材", "砖", "陶瓷", "橡胶", "纸", "水"]:
        if m in low and not (m == "木" and "木质" in mats):
            mats.append("木质" if m == "木" else m)
    return "/".join(colors), "/".join(mats)


def _clean_line(line):
    line = line.strip()
    line = re.sub(r"^[\-\*•·]+\s*", "", line)
    line = re.sub(r"^\d+[\.、\)）]\s*", "", line)
    return line.strip()


def parse_checklist(text):
    """Parse pasted checklist text into requirement dicts.
    Supported: pipe / tab / comma separated columns, or 'name x6' free lines.
    Columns: name | qty | category | color | material | format | note
    """
    items = []
    for raw in str(text or "").splitlines():
        line = _clean_line(raw)
        if not line:
            continue
        if "|" in line:
            parts = [p.strip() for p in line.split("|")]
        elif "\t" in line:
            parts = [p.strip() for p in line.split("\t")]
        elif ("，" in line or "," in line) and len(re.split(r"[,，]", line)) >= 3:
            parts = [p.strip() for p in re.split(r"[,，]", line)]
        else:
            m = re.search(r"(?:[x×*]\s*(\d+)|[\s](\d+)\s*(?:个|张|把|套|件|棵|辆|台|组|块|根|只|份|面|盆|层|排))\s*$", line)
            if m:
                qty = int(m.group(1) or m.group(2))
                parts = [line[:m.start()].strip(), str(qty)]
            else:
                parts = [line]
        parts = (parts + [""] * 7)[:7]
        name = parts[0].strip()
        if not name:
            continue
        if name in ("名称", "资产", "资产名称", "条目", "序号", "name") or (not re.search(r"\d", parts[1]) and parts[0] in ("名称", "资产名")):
            continue
        qty = parse_int(parts[1], 1) if parts[1] else 1
        if qty <= 0:
            qty = 1
        cat = parts[2] if parts[2] in CATEGORIES else (guess_category(name) if not parts[2] else guess_category(parts[2] + " " + name))
        color = parts[3] if parts[3] not in ("-", "—", "无") else ""
        material = parts[4] if parts[4] not in ("-", "—", "无") else ""
        fmt = "/".join(t.lower() for t in split_tags(parts[5]))
        note = parts[6]
        items.append({"name": name, "qty": qty, "category": cat, "color": color,
                      "material": material, "format": fmt, "note": note})
    return items


def _fmt_of(asset):
    return str(asset.get("format") or "").strip().lower().lstrip(".")


def allowed_formats(req):
    tokens = [t.lower().lstrip(".") for t in split_tags(req.get("format"))]
    if tokens:
        if any(t in ("不限", "任意", "any") for t in tokens):
            return ALL_FORMATS
        return tokens
    return DEFAULT_FORMAT_ALLOW.get(req.get("category"), DEFAULT_FORMAT_ALLOW["_"])


def _asset_text(asset, field):
    return _norm(asset.get(field, ""))


def _token_covered(token, assets, field):
    t = _norm(token)
    if not t:
        return True
    base = t[:-1] if t.endswith("色") and len(t) > 1 else ""
    for a in assets:
        hay = _norm(a.get(field, "")) + " " + _norm(a.get("tags", "")) + " " + _norm(a.get("name", ""))
        if t in hay or (base and base in hay):
            return True
    return False


def gen_prompt(req):
    color = req.get("color") or "按清单主色"
    mat = req.get("material") or "按清单材质"
    return ("%s，主色 %s，材质 %s，写实游戏级资产，PBR 材质，低到中等面数，"
            "干净拓扑，独立物件居中，输出 glb/fbx" % (req["name"], color, mat))


def check_project(state):
    checklist = state.get("checklist", [])
    assets = state.get("assets", [])
    rows = []
    color_stat = {}
    material_stat = {}

    for req in checklist:
        linked = [a for a in assets if a.get("req_id") == req.get("id")]
        linked_qty = sum(max(0, parse_int(a.get("qty"), 1)) for a in linked)
        issues = []
        if not linked:
            issues.append("还没有资产 → 先检索下载，或用生成模型补生成")
        color_ok = True
        color_missing = []
        for tok in split_tags(req.get("color")):
            ok = _token_covered(tok, linked, "color")
            if not ok:
                color_ok = False
                color_missing.append(tok)
                color_stat.setdefault(tok, {"required": 0, "covered": 0})
            color_stat.setdefault(tok, {"required": 0, "covered": 0})
            color_stat[tok]["required"] += 1
            if ok:
                color_stat[tok]["covered"] += 1
        material_ok = True
        material_missing = []
        for tok in split_tags(req.get("material")):
            ok = _token_covered(tok, linked, "material")
            if not ok:
                material_ok = False
                material_missing.append(tok)
                material_stat.setdefault(tok, {"required": 0, "covered": 0})
            material_stat.setdefault(tok, {"required": 0, "covered": 0})
            material_stat[tok]["required"] += 1
            if ok:
                material_stat[tok]["covered"] += 1
        allow = allowed_formats(req)
        fmt_ok = True
        if linked:
            fmt_ok = any(_fmt_of(a) in allow for a in linked)
        if linked and color_missing:
            issues.append("缺少颜色：" + "、".join(color_missing))
        if linked and material_missing:
            issues.append("缺少材质：" + "、".join(material_missing))
        if linked and not fmt_ok:
            issues.append("格式不符合：" + "/".join(allow) + "（现有：" + "、".join(sorted({_fmt_of(a) or "未知" for a in linked})) + "）")
        need_qty = max(1, parse_int(req.get("qty"), 1))
        if linked and linked_qty < need_qty:
            issues.append("数量不足：已有 %d / 需要 %d" % (linked_qty, need_qty))
        if not linked:
            status = "missing"
        elif issues:
            status = "partial"
        else:
            status = "covered"
        rows.append({
            "req": req,
            "status": status,
            "issues": issues,
            "linked": [{"id": a.get("id"), "name": a.get("name"), "format": _fmt_of(a),
                        "color": a.get("color", ""), "material": a.get("material", ""),
                        "qty": parse_int(a.get("qty"), 1), "source": a.get("source", "")} for a in linked],
            "linked_qty": linked_qty,
            "need_qty": need_qty,
            "allowed_formats": allow,
            "color_ok": color_ok if linked else False if split_tags(req.get("color")) else True,
            "material_ok": material_ok if linked else False if split_tags(req.get("material")) else True,
            "format_ok": fmt_ok if linked else False,
            "prompt": gen_prompt(req),
        })

    total = len(rows)
    covered = sum(1 for r in rows if r["status"] == "covered")
    partial = sum(1 for r in rows if r["status"] == "partial")
    missing = sum(1 for r in rows if r["status"] == "missing")

    cat_map = {}
    for r in rows:
        c = r["req"].get("category") or "其他"
        cat_map.setdefault(c, {"name": c, "req_count": 0, "covered": 0, "partial": 0, "missing": 0, "asset_count": 0})
        cat_map[c]["req_count"] += 1
        cat_map[c][r["status"]] += 1
    for a in assets:
        c = a.get("category") or "其他"
        cat_map.setdefault(c, {"name": c, "req_count": 0, "covered": 0, "partial": 0, "missing": 0, "asset_count": 0})
        cat_map[c]["asset_count"] += 1

    used_fmt = {}
    for a in assets:
        f = _fmt_of(a) or "未知"
        used_fmt[f] = used_fmt.get(f, 0) + 1
    fmt_warn = []
    for f, n in sorted(used_fmt.items(), key=lambda kv: -kv[1]):
        if f not in ("blend", "fbx", "glb", "gltf", "usd", "usdz", "png", "jpg", "jpeg", "tga", "exr", "hdr"):
            fmt_warn.append("%s ×%d 需要转换或仅作参考" % (f, n))

    d = today()
    gens_today = [g for g in state.get("gens", []) if g.get("date") == d]
    generators = []
    for g in state.get("generators", []):
        used = len([x for x in gens_today if x.get("provider_id") == g.get("id")])
        lim = max(0, parse_int(g.get("daily_limit"), 0))
        unlimited = lim == 0
        generators.append({**g, "daily_limit": lim, "unlimited": unlimited, "used_today": used,
                           "remaining": None if unlimited else max(0, lim - used)})
    queue = [{"req_id": r["req"]["id"], "name": r["req"]["name"], "category": r["req"].get("category", ""),
              "issues": r["issues"], "prompt": r["prompt"]}
             for r in rows if r["status"] != "covered"]

    usage = account_usage(state)
    accounts = []
    for acc in state.get("accounts", []):
        used = usage.get(acc.get("id"), 0)
        lim = max(0, parse_int(acc.get("daily_limit"), 10))
        accounts.append({**acc, "used_today": used, "remaining": max(0, lim - used)})

    return {
        "total": total, "covered": covered, "partial": partial, "missing": missing,
        "coverage": round(covered / total, 4) if total else 0.0,
        "need_qty_total": sum(r["need_qty"] for r in rows),
        "linked_qty_total": sum(r["linked_qty"] for r in rows),
        "colors": [{"name": k, "covered": v["covered"] > 0, "required": v["required"], "covered_count": v["covered"]} for k, v in color_stat.items()],
        "materials": [{"name": k, "covered": v["covered"] > 0, "required": v["required"], "covered_count": v["covered"]} for k, v in material_stat.items()],
        "categories": sorted(cat_map.values(), key=lambda x: -x["req_count"]),
        "rows": rows,
        "formats_used": used_fmt,
        "format_warn": fmt_warn,
        "generators": generators,
        "gens_today": len(gens_today),
        "gen_queue": queue,
        "accounts": accounts,
        "date": d,
    }


def account_usage(state, day=None):
    day = day or today()
    usage = {}
    for rec in state.get("downloads", []):
        if rec.get("date") == day:
            acc = rec.get("account_id")
            usage[acc] = usage.get(acc, 0) + max(0, parse_int(rec.get("qty"), 1))
    return usage


def _next_id(prefix, items, width=3):
    mx = 0
    for it in items:
        m = re.search(r"(\d+)$", str(it.get("id", "")))
        if m:
            mx = max(mx, int(m.group(1)))
    return "%s-%0*d" % (prefix, width, mx + 1)


# ---------------- mutation helpers ----------------

def import_checklist(state, text, replace=False):
    items = parse_checklist(text)
    if replace:
        old_ids = {r.get("id") for r in state.get("checklist", [])}
        state["checklist"] = []
        for a in state.get("assets", []):
            if a.get("req_id") in old_ids:
                a["req_id"] = ""
    added = []
    for it in items:
        it["id"] = _next_id("R", state["checklist"], 3)
        it["name"] = it["name"][:120]
        state["checklist"].append(it)
        added.append(it)
    return added


def add_asset(state, data):
    fmt = str(data.get("format") or "").strip().lower().lstrip(".")
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("资产名称不能为空")
    cnt = len(state.get("assets", [])) + 1
    asset = {
        "id": _next_id("A", state.get("assets", []), 4),
        "name": name[:160],
        "category": data.get("category") if data.get("category") in CATEGORIES else guess_category(name),
        "color": str(data.get("color") or "").strip(),
        "material": str(data.get("material") or "").strip(),
        "format": fmt or "other",
        "qty": max(1, parse_int(data.get("qty"), 1)),
        "source": str(data.get("source") or "手动登记").strip(),
        "path": str(data.get("path") or "").strip(),
        "req_id": str(data.get("req_id") or "").strip(),
        "note": str(data.get("note") or "").strip(),
        "created": int(time.time()),
    }
    state["assets"].append(asset)
    return asset


def update_asset(state, aid, patch):
    for a in state.get("assets", []):
        if a.get("id") == aid:
            for k in ("name", "category", "color", "material", "format", "source", "path", "req_id", "note"):
                if k in patch:
                    v = str(patch[k] or "").strip()
                    if k == "format":
                        v = v.lower().lstrip(".")
                    if k == "category" and v not in CATEGORIES:
                        v = "其他"
                    a[k] = v[:200]
            if "qty" in patch:
                a["qty"] = max(1, parse_int(patch["qty"], 1))
            return a
    raise ValueError("资产不存在")


def scan_folder(state, path, auto_category=True):
    p = Path(str(path or "").strip().strip('"'))
    if not p.exists() or not p.is_dir():
        raise ValueError("文件夹不存在：%s" % path)
    added = []
    count = 0
    for cur, dirs, files in os.walk(p):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for fn in files:
            ext = fn.rsplit(".", 1)[-1].lower() if "." in fn else ""
            if ext not in ALL_FORMATS:  # skip non-asset files (txt/md/json/...)
                continue
            if ext == "other":
                continue
            count += 1
            if count > 500:
                return added, True
            stem = fn.rsplit(".", 1)[0]
            col, mat = guess_color_material(stem)
            try:
                rel = str(Path(cur, fn).relative_to(p))
            except Exception:
                rel = str(Path(cur, fn))
            a = add_asset(state, {
                "name": stem, "category": guess_category(stem) if auto_category else "其他",
                "color": col, "material": mat, "format": ext, "source": "本地文件夹",
                "path": str(Path(cur, fn)), "note": rel,
            })
            added.append(a)
    return added, False


def auto_bind(state):
    """Bind unbound assets to requirements by name containment (conservative)."""
    bound = 0
    reqs = state.get("checklist", [])
    for a in state.get("assets", []):
        if a.get("req_id"):
            continue
        an = _norm(a.get("name"))
        best = None
        for r in reqs:
            rn = _norm(r.get("name"))
            if not rn or not an:
                continue
            if rn in an or an in rn:
                best = r
                break
        if best:
            a["req_id"] = best["id"]
            bound += 1
    return bound


def record_download(state, data):
    accounts = state.get("accounts", [])
    acc_id = str(data.get("account_id") or "").strip()
    acc = next((x for x in accounts if x.get("id") == acc_id), None)
    if not acc:
        raise ValueError("请先选择下载账号")
    qty = max(1, parse_int(data.get("qty"), 1))
    used = account_usage(state).get(acc_id, 0)
    lim = max(0, parse_int(acc.get("daily_limit"), 10))
    if used + qty > lim:
        raise ValueError("超出今日额度：已用 %d / 上限 %d，还可下载 %d" % (used, lim, max(0, lim - used)))
    rec = {
        "id": _next_id("D", state.get("downloads", []), 4),
        "date": today(),
        "account_id": acc_id,
        "site": acc.get("site", ""),
        "item": str(data.get("item") or "").strip()[:120] or "未填写资产名",
        "qty": qty,
        "note": str(data.get("note") or "").strip()[:200],
        "ts": int(time.time()),
    }
    state["downloads"].append(rec)
    return rec


def add_generator(state, data):
    name = str(data.get("name") or "").strip()[:80]
    if not name:
        raise ValueError("请填写生成后端名称")
    kind = data.get("kind") if data.get("kind") in ("local", "cloud", "saas") else "local"
    gen = {
        "id": _next_id("G", state.get("generators", []), 2),
        "name": name,
        "kind": kind,
        "model": str(data.get("model") or "").strip()[:80],
        "endpoint": str(data.get("endpoint") or "").strip()[:300],
        "daily_limit": max(0, parse_int(data.get("daily_limit"), 0)),
        "note": str(data.get("note") or "").strip()[:200],
    }
    state.setdefault("generators", []).append(gen)
    return gen


def record_generated_asset(state, provider_id, req_id, note="", result=None):
    """登记外部生成结果，并自动计入额度、入库和绑定需求。"""
    result = result if isinstance(result, dict) else {}
    provider = next((g for g in state.get("generators", []) if g.get("id") == provider_id), None)
    if not provider:
        raise ValueError("请先选择生成后端（本地 / 云服务器 / 平台）")
    req = next((r for r in state.get("checklist", []) if r.get("id") == req_id), None)
    if not req:
        raise ValueError("需求条目不存在")
    d = today()
    used = len([g for g in state.get("gens", []) if g.get("date") == d and g.get("provider_id") == provider_id])
    lim = max(0, parse_int(provider.get("daily_limit"), 0))
    if lim > 0 and used >= lim:
        raise ValueError("「%s」今日额度已用完（%d/%d），可切换其他后端、等次日或调整上限" % (provider.get("name"), used, lim))
    gen = {
        "id": _next_id("T", state.get("gens", []), 4),
        "date": d,
        "provider_id": provider_id,
        "provider_name": provider.get("name", ""),
        "req_id": req_id,
        "name": req["name"],
        "prompt": gen_prompt(req),
        "note": str(note or "").strip()[:200],
        "ts": int(time.time()),
    }
    state.setdefault("gens", []).append(gen)
    asset = add_asset(state, {
        "name": str(result.get("name") or ("生成-" + req["name"])),
        "category": req.get("category", "其他"),
        "color": result.get("color", req.get("color", "")),
        "material": result.get("material", req.get("material", "")),
        "format": result.get("format") or "glb",
        "qty": result.get("qty") or 1,
        "source": provider.get("name", "模型") + " 生成",
        "path": result.get("path", ""),
        "req_id": req_id,
        "note": "由「%s」生成并登记" % provider.get("name", "模型"),
    })
    gen["asset_id"] = asset["id"]
    return gen, asset


def generate(state, provider_id, req_id, note="", result=None):
    """兼容旧调用；新代码应使用 record_generated_asset。"""
    return record_generated_asset(state, provider_id, req_id, note, result=result)


# ---------------- CSV export ----------------

def export_csv(state, kind):
    report = check_project(state)
    buf = io.StringIO()
    w = csv.writer(buf)
    if kind == "missing":
        w.writerow(["编号", "名称", "类别", "需要数量", "已有数量", "颜色", "材质", "格式要求", "状态", "问题", "生成提示词"])
        for r in report["rows"]:
            q = r["req"]
            w.writerow([q["id"], q["name"], q.get("category", ""), r["need_qty"], r["linked_qty"],
                        q.get("color", ""), q.get("material", ""), "/".join(r["allowed_formats"]),
                        {"covered": "已覆盖", "partial": "部分覆盖", "missing": "缺漏"}[r["status"]],
                        "；".join(r["issues"]), r["prompt"]])
    elif kind == "assets":
        w.writerow(["资产编号", "资产名称", "类别", "颜色", "材质", "格式", "数量", "来源", "归属需求编号", "归属需求", "路径/备注"])
        req_map = {r["id"]: r["name"] for r in state.get("checklist", [])}
        for a in state.get("assets", []):
            w.writerow([a.get("id"), a.get("name"), a.get("category"), a.get("color"), a.get("material"),
                        a.get("format"), a.get("qty"), a.get("source"), a.get("req_id", ""),
                        req_map.get(a.get("req_id"), ""), a.get("path") or a.get("note", "")])
    else:  # summary
        w.writerow(["指标", "数值"])
        w.writerow(["日期", report["date"]])
        w.writerow(["需求条目数", report["total"]])
        w.writerow(["已覆盖", report["covered"]])
        w.writerow(["部分覆盖", report["partial"]])
        w.writerow(["缺漏", report["missing"]])
        w.writerow(["覆盖率", "%.1f%%" % (report["coverage"] * 100)])
        w.writerow(["需要总数量", report["need_qty_total"]])
        w.writerow(["已绑定数量", report["linked_qty_total"]])
        w.writerow(["今日模型生成次数", report["gens_today"]])
    text = buf.getvalue()
    return "\ufeff" + text  # Excel friendly


def reset_state():
    st = store.default_state()
    store.save(st)
    return st
