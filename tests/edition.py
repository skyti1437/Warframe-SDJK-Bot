"""独立源码测试的版本夹具。只从本仓清单识别当前插件，不搜索相邻目录。"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def read_profile(root):
    path = root / "profile.json"
    if path.is_file():
        return json.loads(path.read_bytes())
    # 同一组指令夹具还要在安装清单引入前的 1.5.0 上回放。
    import yaml

    meta = yaml.safe_load((root / "metadata.yaml").read_bytes())
    if meta.get("version") != "v1.5.0" or (root / "core/profile.py").exists():
        raise FileNotFoundError("Missing installation profile")
    return {"plugin_id": meta["name"], "brand": meta["display_name"], "shell": "ui_orokin"}


PROFILE = read_profile(ROOT)
MODERN = PROFILE["shell"] == "ui_modern"
PLUGIN_ID = PROFILE["plugin_id"]
RENDER_PATH = "presentation/render.py" if MODERN else "ui_orokin/render.py"


def adapter(name="aiocqhttp"):
    """模拟宿主按当前会话找到适配器，仍经过插件的投递权限判断。"""
    return SimpleNamespace(meta=lambda: SimpleNamespace(name=name))


def enable_fixture_push(host, channel="aiocqhttp"):
    """使用支持主动消息的测试通道，权限关闭和只读通道另行断言。"""
    host.lab_push_enabled = True
    if not hasattr(host, "context"):
        host.context = SimpleNamespace()
    host.context.get_platform_inst = lambda _: adapter(channel)
    return host


def detailed_renderer(base):
    """几何断言使用两版都支持的明细排版。默认外观由整卡测试独立覆盖。"""
    if not MODERN:
        return base

    class DetailedRenderer(base):
        lab_card_layout = "classic"

    return DetailedRenderer
