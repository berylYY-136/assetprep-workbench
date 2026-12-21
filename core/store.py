# -*- coding: utf-8 -*-
"""AssetPrep workspace JSON persistence (standard library only)."""
import json
import os
import threading
from contextlib import contextmanager
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
_ws_env = os.environ.get("ASSETPREP_WORKSPACE")
WS = Path(_ws_env) if _ws_env else BASE / "workspace"
STATE_FILE = WS / "project.json"
_LOCK = threading.RLock()


def default_generator():
    return {
        "id": "G-01",
        "name": "Tripo 官方（免费）",
        "kind": "saas",
        "model": "Tripo",
        "endpoint": "https://www.tripo3d.ai",
        "daily_limit": 13,
        "note": "第三方平台，作为可选的生成后端之一",
    }


def default_state():
    return {
        "project": "仿真场景资产筹备",
        "checklist": [],
        "assets": [],
        "accounts": [],
        "downloads": [],
        "generators": [],
        "gens": [],
    }


def load():
    with _LOCK:
        WS.mkdir(parents=True, exist_ok=True)
        if not STATE_FILE.exists():
            return default_state()
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return default_state()
        state = default_state()
        if isinstance(data, dict):
            for k in ("project", "checklist", "assets", "accounts", "downloads"):
                if k in data:
                    state[k] = data[k]
            if "generators" in data:
                state["generators"] = data["generators"]
                state["gens"] = data.get("gens", [])
            elif "tripo_gens" in data or "tripo_limit" in data:
                # 旧版数据迁移：Tripo 只是生成后端中的一种
                g = default_generator()
                g["daily_limit"] = int(data.get("tripo_limit", 13) or 0)
                state["generators"] = [g]
                state["gens"] = [{**x, "provider_id": "G-01"} for x in data.get("tripo_gens", [])]
        return state


def save(state):
    with _LOCK:
        WS.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.replace(tmp, STATE_FILE)
        finally:
            if tmp.exists():
                tmp.unlink()
        return state


def update(mutator):
    """在同一把锁内完成读取、修改与保存，返回保存后的项目状态。"""
    with _LOCK:
        state = load()
        mutator(state)
        return save(state)


@contextmanager
def transaction():
    """把一组读取与写入操作作为单个进程内事务执行。"""
    with _LOCK:
        yield
