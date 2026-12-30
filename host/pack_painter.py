"""将一次回复绑定到同一份已审核布局。原卡、纯文本、按钮及发送预算由宿主负责。"""

from __future__ import annotations

from dataclasses import replace
from io import BytesIO
import secrets
import time

if "." in __package__:
    from ..core import i18n
    from ..core.card_text import _plain_parts
    from ..presentation.interfaces import archive, catalog, model, samples, schema
else:
    from core import i18n
    from core.card_text import _plain_parts
    from presentation.interfaces import archive, catalog, model, samples, schema

from .contracts import RenderResult
from .interface_rows import display_for, plain_lines, legend


def plan(reply, parsed, resolve):
    lang = "tc" if i18n.uses_tc_pack() else "en" if i18n.is_en() else "zh"
    route = getattr(parsed, "command", None)
    selected = resolve("card:" + route) if route and not reply.pages else None
    if selected is not None:
        data = display_for(reply, route)
        if data and data.items:
            pack = selected
            source_page = reply.card_page()
            sheet = model.Sheet(
                route,
                lang,
                reply.title,
                model.rows_for(route, data.items),
                plain_lines(data.intro),
                plain_lines(legend(data.notes, lang) if route in ("wr", "rm") else data.notes),
                reply.footer,
                source_page.page_position if source_page else reply.page_position,
            )
            layout = pack.docs[f"cards/{route}.json"]
            pages = sheet.pages(layout)
            # 分页时始终保留全表口径。仅当本页统计已覆盖全部指标时省去重复摘要。
            if data.summary:
                metrics = next(
                    (
                        node["fields"]
                        for node in layout["layout"]["children"]
                        if node["type"] == "stats"
                    ),
                    [],
                )
                if len(pages) > 1 or set(metrics) != set(catalog.METRICS[route]):
                    pages = tuple(
                        replace(part, intro=(data.summary, *part.intro)) for part in pages
                    )
            if len(pages) > 1:
                # 先生成原生分页结构，宿主仍按普通图片额度核对。每页保留同一组行的文字回退。
                reply = replace(
                    reply,
                    semantic=None,
                    pages=[(p.title + f"  {p.page[0]}/{p.page[1]}", p.text()) for p in pages],
                )
            return reply, tuple(model.Binding(pack, p) for p in pages)
    pack = resolve("card:default")
    if pack is None or not route:
        return reply, ()
    result = []
    for i, (title, lines) in enumerate(reply.pages or [(reply.title, reply.lines)]):
        page = reply.card_page(i)
        if route in ("wr", "rm"):
            lines = legend(lines, lang)
        title, plain, footer, _ = _plain_parts(title, lines, reply.footer)
        if not plain or len(plain) > 150:
            return reply, ()
        sheet = model.Sheet(
            "default",
            lang,
            title,
            intro=tuple(plain),
            footer=footer,
            page=page.page_position if page else None,
        )
        result.append(model.Binding(pack, sheet))
    return reply, tuple(result)


def _painter(pack, sheet, fonts, until=None):
    from importlib import import_module

    prefix = __package__.removesuffix("host")
    paint = import_module(f"{prefix}presentation.interfaces.paint")
    schema.require(fonts is not None, "fonts", "missing_font")
    if hasattr(fonts, "covers_card"):
        schema.require(
            fonts.covers_card(sheet.title, sheet.text(), sheet.footer), "fonts", "missing_font"
        )
    return paint.Painter(pack, fonts, sheet, until=until)


def _image(pack, sheet, fonts, until=None):
    painter = _painter(pack, sheet, fonts, until)
    return painter.render(), painter.wraps


def render(binding, renderer, fonts=None):
    needs = False
    if fonts is None:
        if i18n.required_font_pack():
            fonts = renderer.locale_fonts()
        else:
            if getattr(renderer, "asset_packs", None) is not None:
                needs = renderer.refresh_asset_fonts()
            else:
                needs = False
            fonts = renderer.fonts
    image, _ = _image(binding.pack, binding.sheet, fonts)
    path = renderer.cache_dir / ("card_" + secrets.token_hex(10) + ".png")
    try:
        image.save(path, format="PNG", compress_level=3)
        return RenderResult(str(path), needs_fonts=bool(needs))
    except Exception:
        path.unlink(missing_ok=True)
        raise
    finally:
        image.close()


def _fonts(renderer, lang):
    if lang == "tc":
        # 缺少完整繁中字库时只在匿名样例使用预览子集。聊天入口绝不引用该子集。
        try:
            if fonts := renderer.tc_fonts():
                return fonts, False
        except (RuntimeError, OSError, ValueError, AttributeError, KeyError):
            pass
        return samples.tc_preview(), True
    return renderer.fonts, False


def preview(renderer, pack, body):
    route, lang = body["sample"], body["locale"]
    schema.require(
        type(route) is str and route in pack.manifest["cards"] and lang in catalog.LANGS,
        "sample",
        "choice",
    )
    schema.require(isinstance(body["case"], str), "case")
    sheet = samples.sample(route, lang, body["case"])
    if sheet.route == "default" and "default" not in pack.manifest["cards"]:
        return {"native": True, "image": "", "page": 1, "pages": 1}
    pages = sheet.pages(pack.docs[f"cards/{sheet.route}.json"])
    i = body["page"]
    schema.require(type(i) is int and 1 <= i <= len(pages), "page", "range")
    fonts, limited = _fonts(renderer, lang)
    img, wraps = _image(pack, pages[i - 1], fonts)
    with img:
        w, h = img.size
        img.thumbnail((860, 3600))
        out = BytesIO()
        img.save(out, format="PNG")
    return {
        "image": "data:image/png;base64," + archive.encoded(out.getvalue()),
        "width": w,
        "height": h,
        "page": i,
        "pages": len(pages),
        "wraps": wraps,
        "limited": limited,
        "size": len(pack.raw),
        "digest": pack.digest,
    }


def check_pack(renderer, pack):
    """安装前用固定样例检验数据排版。真实内容过长时仍走有界回退。"""
    results = []
    deadline = time.monotonic() + 12
    if not pack.manifest["cards"]:
        return results
    for lang in catalog.LANGS:
        fonts, limited = _fonts(renderer, lang)
        for route in pack.manifest["cards"]:
            sheet = samples.sample(route, lang)
            try:
                # 归档入口已逐张解码并重新编码素材。复核只用高度和折行数，不分配整张位图。
                painter = _painter(pack, sheet, fonts, deadline)
                height = painter.measure()
            except schema.Invalid as exc:
                if exc.path == "layout":
                    raise schema.Invalid(f"cards/{route}.json", exc.reason, lang) from exc
                raise
            results.append(
                {
                    "route": route,
                    "locale": lang,
                    "height": height,
                    "wraps": painter.wraps,
                    "limited": limited,
                }
            )
    return results
