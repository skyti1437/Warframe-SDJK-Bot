"""按职责核对拆分前的语言行为，报告仍保留实际源文件和行号。"""

from pathlib import Path

from edition import RENDER_PATH

# 两版都带皮肤绘制器。经典版还会使用自己的原生绘制器。
RENDER_DOMAINS = {"ui_orokin/render.py", "presentation/render.py"}
RENDER_UNITS = {
    RENDER_PATH,
    "presentation/render.py",
    "presentation/layout_rules.py",
    "presentation/renderer_base.py",
}

# 只在复核已登记的消费者时归并模块。所有子文件仍逐一参与扫描。
UNITS = {
    "core/sources": "core/api_client.py",
    "core/formatting": "core/formatters.py",
    "core/worldstate": "core/de_worldstate.py",
    "core/messages": "core/ui_messages.py",
    "core/notifications": "core/push.py",
    "host/panel": "host/webpanel.py",
    "host/tasks": "main.py",
}


def unit(file: str) -> str:
    if file in RENDER_DOMAINS:
        return file
    if file in RENDER_UNITS or file.startswith("presentation/card_render/"):
        return "presentation/render.py"
    if file == "core/display_values.py":
        return "core/formatters.py"
    return UNITS.get(Path(file).parent.as_posix(), file)


def scanned(root):
    return sorted(
        [
            root / "main.py",
            *(root / "core").rglob("*.py"),
            *(root / name for name in RENDER_UNITS),
            *(root / "presentation/card_render").rglob("*.py"),
            root / "host/webpanel.py",
            *(root / "host/panel").rglob("*.py"),
            *(root / "host/tasks").rglob("*.py"),
            root / "host/panel_status.py",
            root / "host/fissure_view.py",
            root / "host/loadout_compare.py",
        ]
    )


def original_scope(name, scope):
    if name == "presentation/card_render/context.py" and scope == "describe":
        return "ImageRenderer._render"
    if name == "presentation/layout_rules.py":
        return scope.removeprefix("LayoutRules.")
    if name == "presentation/renderer_base.py":
        return scope.replace("RendererBase.", "ImageRenderer.", 1)
    if name.startswith("core/notifications/") and scope.startswith("_ev_"):
        return "PushDaemon._snapshot_diff." + scope
    # 仅以下四个已登记方法换了宿主类。保留历史指纹，新增分支仍需审查。
    old = {
        ("core/sources/missions.py", "MissionSource._resolve_alert_items"),
        ("core/sources/market_search.py", "MarketSearch.nearmiss_riven_weapons"),
        ("core/sources/market_search.py", "MarketSearch.riven_family"),
        ("core/sources/market_search.py", "MarketSearch.suggest_riven_weapons"),
    }
    return "WarframeClient." + scope.split(".", 1)[1] if (name, scope) in old else scope
