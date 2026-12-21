# -*- coding: utf-8 -*-
"""AssetPrep 场景资产筹备工作台 — local web server (standard library only)."""
import json
import os
import sys
import traceback
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote, quote

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

from core import store, check  # noqa: E402

WEB = BASE / "web"
SERVER_NAME = "AssetPrep/1.1"
PORT = int(os.environ.get("ASSETPREP_PORT", "8765"))


def snapshot():
    st = store.load()
    report = check.check_project(st)
    return {
        "ok": True,
        "state": st,
        "report": report,
        "meta": {
            "server": SERVER_NAME,
            "categories": check.CATEGORIES,
            "formats": check.ALL_FORMATS,
            "compat": check.FORMAT_ROWS,
            "sample": check.SAMPLE_CHECKLIST,
            "workspace": str(store.STATE_FILE),
        },
    }


def _clean_patch(patch, allowed):
    return {k: v for k, v in (patch or {}).items() if k in allowed}


class Handler(BaseHTTPRequestHandler):
    server_version = SERVER_NAME

    def log_message(self, fmt, *args):
        pass

    # ---------- helpers ----------
    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except BrokenPipeError:
            pass

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _err(self, msg, code=400):
        self._json({"ok": False, "error": str(msg)}, code)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return {}
        raw = self.rfile.read(n)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            raise ValueError("请求体不是合法 JSON")

    # ---------- GET ----------
    def do_GET(self):
        u = urlparse(self.path)
        p = u.path
        try:
            if p in ("/", "/index.html"):
                f = WEB / "index.html"
                if not f.exists():
                    return self._send(500, "web/index.html 缺失")
                return self._send(200, f.read_bytes(), "text/html; charset=utf-8")
            if p.startswith("/web/"):
                f = (WEB / unquote(p[5:])).resolve()
                if not str(f).startswith(str(WEB.resolve())) or not f.is_file():
                    return self._send(404, "not found")
                ctype = "application/octet-stream"
                if f.suffix == ".css":
                    ctype = "text/css; charset=utf-8"
                elif f.suffix == ".js":
                    ctype = "application/javascript; charset=utf-8"
                return self._send(200, f.read_bytes(), ctype)
            if p == "/api/state":
                return self._json(snapshot())
            if p == "/api/export":
                q = parse_qs(u.query)
                kind = (q.get("kind") or ["summary"])[0]
                if kind not in ("missing", "assets", "summary"):
                    kind = "summary"
                st = store.load()
                csv_text = check.export_csv(st, kind)
                fname = {"missing": "缺漏清单.csv", "assets": "资产库.csv", "summary": "筹备汇总.csv"}[kind]
                ascii_name = {"missing": "missing.csv", "assets": "assets.csv", "summary": "summary.csv"}[kind]
                extra = {"Content-Disposition": "attachment; filename=\"" + ascii_name + "\"; filename*=UTF-8''" + quote(fname)}
                return self._send(200, csv_text, "text/csv; charset=utf-8", extra)
            if p == "/api/health":
                return self._json({"ok": True, "server": SERVER_NAME})
            return self._send(404, "not found")
        except Exception as e:
            traceback.print_exc()
            return self._err("服务端错误：%s" % e, 500)

    # ---------- POST ----------
    def do_POST(self):
        with store.transaction():
            return self._do_POST_transaction()

    def _do_POST_transaction(self):
        u = urlparse(self.path)
        p = u.path
        try:
            data = self._body()
            st = store.load()
            if p == "/api/checklist":
                action = data.get("action") or "import"
                if action == "import":
                    text = str(data.get("text") or "")
                    if not text.strip():
                        return self._err("清单内容为空")
                    if data.get("replace"):
                        old_ids = {r.get("id") for r in st.get("checklist", [])}
                        st["checklist"] = []
                        for a in st.get("assets", []):
                            if a.get("req_id") in old_ids:
                                a["req_id"] = ""
                    added = check.import_checklist(st, text)
                    if not added:
                        return self._err("没有解析出条目，请检查格式：名称 | 数量 | 类别 | 颜色 | 材质 | 格式 | 备注")
                elif action == "new":
                    req = {
                        "id": check._next_id("R", st.get("checklist", []), 3),
                        "name": str(data.get("name") or "").strip()[:120],
                        "qty": max(1, check.parse_int(data.get("qty"), 1)),
                        "category": data.get("category") if data.get("category") in check.CATEGORIES else check.guess_category(data.get("name", "")),
                        "color": str(data.get("color") or "").strip()[:120],
                        "material": str(data.get("material") or "").strip()[:120],
                        "format": "/".join(t.lower() for t in check.split_tags(data.get("format")))[:120],
                        "note": str(data.get("note") or "").strip()[:300],
                    }
                    if not req["name"]:
                        return self._err("名称不能为空")
                    st.setdefault("checklist", []).append(req)
                elif action == "update":
                    rid = data.get("id")
                    req = next((r for r in st.get("checklist", []) if r.get("id") == rid), None)
                    if not req:
                        return self._err("条目不存在")
                    patch = data.get("patch") or {}
                    for k in ("name", "color", "material", "format", "note"):
                        if k in patch:
                            req[k] = str(patch[k] or "").strip()[:200]
                    if "category" in patch:
                        req["category"] = patch["category"] if patch["category"] in check.CATEGORIES else "其他"
                    if "qty" in patch:
                        req["qty"] = max(1, check.parse_int(patch["qty"], 1))
                elif action == "delete":
                    rid = data.get("id")
                    st["checklist"] = [r for r in st.get("checklist", []) if r.get("id") != rid]
                    for a in st.get("assets", []):
                        if a.get("req_id") == rid:
                            a["req_id"] = ""
                else:
                    return self._err("未知 action")
                store.save(st)
                return self._json(snapshot())

            if p == "/api/asset":
                action = data.get("action") or "new"
                if action == "new":
                    a = check.add_asset(st, data)
                    store.save(st)
                    return self._json({**snapshot(), "asset": a})
                if action == "update":
                    check.update_asset(st, data.get("id"), data.get("patch") or {})
                elif action == "delete":
                    st["assets"] = [a for a in st.get("assets", []) if a.get("id") != data.get("id")]
                else:
                    return self._err("未知 action")
                store.save(st)
                return self._json(snapshot())

            if p == "/api/scan":
                added, truncated = check.scan_folder(st, data.get("path"))
                if not added:
                    return self._err("没有在该文件夹找到可识别的资产文件（支持 blend/fbx/glb/usd/obj/贴图等）")
                store.save(st)
                return self._json({**snapshot(), "added": len(added), "truncated": truncated})

            if p == "/api/auto_bind":
                bound = check.auto_bind(st)
                store.save(st)
                return self._json({**snapshot(), "bound": bound})

            if p == "/api/account":
                action = data.get("action") or "new"
                if action == "new":
                    site = str(data.get("site") or "").strip()[:80]
                    if not site:
                        return self._err("请填写来源站点")
                    name = str(data.get("name") or "").strip()[:80] or "账号%d" % (len(st.get("accounts", [])) + 1)
                    acc = {
                        "id": check._next_id("ACC", st.get("accounts", []), 2),
                        "site": site, "name": name,
                        "daily_limit": max(1, check.parse_int(data.get("daily_limit"), 10)),
                        "note": str(data.get("note") or "").strip()[:200],
                    }
                    st.setdefault("accounts", []).append(acc)
                elif action == "update":
                    acc = next((a for a in st.get("accounts", []) if a.get("id") == data.get("id")), None)
                    if not acc:
                        return self._err("账号不存在")
                    patch = data.get("patch") or {}
                    for k in ("site", "name", "note"):
                        if k in patch:
                            acc[k] = str(patch[k] or "").strip()[:200]
                    if "daily_limit" in patch:
                        acc["daily_limit"] = max(1, check.parse_int(patch["daily_limit"], 10))
                elif action == "delete":
                    st["accounts"] = [a for a in st.get("accounts", []) if a.get("id") != data.get("id")]
                    st["downloads"] = [d for d in st.get("downloads", []) if d.get("account_id") != data.get("id")]
                else:
                    return self._err("未知 action")
                store.save(st)
                return self._json(snapshot())

            if p == "/api/download":
                rec = check.record_download(st, data)
                store.save(st)
                return self._json({**snapshot(), "record": rec})

            if p == "/api/generator":
                action = data.get("action") or "new"
                if action == "new":
                    gen = check.add_generator(st, data)
                    store.save(st)
                    return self._json({**snapshot(), "generator": gen})
                gid = data.get("id")
                g = next((x for x in st.get("generators", []) if x.get("id") == gid), None)
                if not g:
                    return self._err("生成后端不存在")
                if action == "update":
                    patch = data.get("patch") or {}
                    for k in ("name", "model", "endpoint", "note"):
                        if k in patch:
                            g[k] = str(patch[k] or "").strip()[:300]
                    if "kind" in patch and patch["kind"] in ("local", "cloud", "saas"):
                        g["kind"] = patch["kind"]
                    if "daily_limit" in patch:
                        g["daily_limit"] = max(0, check.parse_int(patch["daily_limit"], 0))
                elif action == "delete":
                    st["generators"] = [x for x in st.get("generators", []) if x.get("id") != gid]
                else:
                    return self._err("未知 action")
                store.save(st)
                return self._json(snapshot())

            if p == "/api/generate":
                action = data.get("action") or "generate"
                if action == "generate":
                    gen, asset = check.record_generated_asset(
                        st, data.get("provider_id"), data.get("req_id"), data.get("note", ""),
                        result=data.get("result"),
                    )
                    store.save(st)
                    return self._json({**snapshot(), "gen": gen, "asset": asset})
                if action == "undo_last":
                    gens = [g for g in st.get("gens", []) if g.get("date") == check.today()]
                    if not gens:
                        return self._err("今天还没有生成记录")
                    last = gens[-1]
                    st["gens"] = [g for g in st["gens"] if g.get("id") != last["id"]]
                    aid = last.get("asset_id")
                    if aid:
                        st["assets"] = [a for a in st.get("assets", []) if a.get("id") != aid]
                    else:
                        for a in reversed(st.get("assets", [])):
                            if a.get("req_id") == last.get("req_id") and a.get("source", "").endswith("生成"):
                                aid = a.get("id")
                                break
                        st["assets"] = [a for a in st.get("assets", []) if a.get("id") != aid]
                    store.save(st)
                    return self._json({**snapshot(), "removed": last["id"]})
                return self._err("未知 action")

            if p == "/api/reset":
                return self._json(snapshot_from(check.reset_state()))

            return self._send(404, "not found")
        except ValueError as e:
            return self._err(str(e), 400)
        except Exception as e:
            traceback.print_exc()
            return self._err("服务端错误：%s" % e, 500)


def snapshot_from(st):
    report = check.check_project(st)
    return {
        "ok": True, "state": st, "report": report,
        "meta": {
            "server": SERVER_NAME, "categories": check.CATEGORIES, "formats": check.ALL_FORMATS,
            "compat": check.FORMAT_ROWS, "sample": check.SAMPLE_CHECKLIST, "workspace": str(store.STATE_FILE),
        },
    }


def main():
    host = os.environ.get("ASSETPREP_HOST", "127.0.0.1")
    httpd = ThreadingHTTPServer((host, PORT), Handler)
    print("AssetPrep running at http://%s:%d" % (host, PORT))
    print("数据文件：%s" % store.STATE_FILE)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
