"""两个渲染器共用的字体生命周期、换行算法、单元格绘制和文件清理。"""

from __future__ import annotations
import time
from pathlib import Path
from types import ModuleType

if "." in __package__:
    from ..core import i18n
    from ..core.card_document import _POL_MARK_RE, _SEG_MARK_RE, _is_fast_tent_task
    from ..core.card_fonts import SS
else:
    from core import i18n
    from core.card_document import _POL_MARK_RE, _SEG_MARK_RE, _is_fast_tent_task
    from core.card_fonts import SS

from .layout_rules import _BUILD_EQUIPMENT_COLUMNS, _BUILD_NUMBER_COLUMNS, _NO_LINE_START, _mix


class RendererBase:
    """子类绑定自己的样式、绘图缓存和字体适配器。"""

    _drawing: ModuleType

    def _wrap_kv_value(self, text: str, font, budget: float, measure, *, strict=False) -> list[str]:
        """值列内折行：优先在「｜」分隔处断开（断处的分隔符省略），单段仍超宽再按字折。"""
        parts = text.split("｜")
        if len(parts) < 2:
            return self._wrap_cached(text, font, budget, strict=strict)

        def width(t: str) -> float:
            # 与 _wrap 同口径：染段标记零宽；极性标记按图标宽度计（不按「⟦pol:…⟧」这串字符算）
            return self._drawing._inline_width(measure, font, t) / SS

        out: list[str] = []
        cur = ""
        for part in parts:
            cand = f"{cur}｜{part}" if cur else part
            if not cur or width(cand) <= budget:
                cur = cand
                continue
            out.append(cur)
            cur = part
        out.append(cur)
        segs: list[str] = []
        for seg in out:
            segs += (
                self._wrap_cached(seg, font, budget, strict=strict)
                if width(seg) > budget
                else [seg]
            )
        return segs

    @property
    def theme_dir(self) -> Path:
        """主题图片（背景图 bg.png / 角标 logo.png）：plugin_data/<插件>/theme/。"""
        return self.cache_dir.parent / "theme"

    @property
    def appearance_path(self) -> Path:
        """外观设置（字体选择 / 主题）：plugin_data/<插件>/appearance.json，运维面板写。"""
        return self.cache_dir.parent / "appearance.json"

    def load_appearance(self) -> dict:
        try:
            import json

            data = json.loads(self.appearance_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - 没有 / 坏了都按默认
            return {}
        return data if isinstance(data, dict) else {}

    @property
    def user_font_dir(self) -> Path:
        """用户字体目录（plugin_data/<插件>/fonts/；运维面板下载完整字库的落点）。"""
        return self.cache_dir.parent / "fonts"

    def release_cached_data(self):
        with self._fonts_lock:
            self.fonts = None
            self._wrap_cache = {}

    def reload_fonts(self) -> None:
        """按用户配置构建一整代字体，完成后一次发布。"""
        if self._drawing.Image is None:
            return
        with self._fonts_lock:
            app = self.load_appearance()
            pr, pb = app.get("font_regular"), app.get("font_bold")
            current = self.fonts
            self.fonts = self._drawing._Fonts(
                user_dirs=self._user_dirs,
                prefer_regular=Path(pr) if pr else None,
                prefer_bold=Path(pb) if pb else None,
                enhanced=current.enhanced if current is not None else None,
                system=self._fonts_ready,
            )

    @classmethod
    def asset_font_pack(cls):
        return i18n.locale_spec().font_profile or cls._drawing._Fonts.ENHANCED

    def locale_fonts(self):
        return self._drawing.locale_fonts(self.asset_packs, i18n.required_font_pack())

    def tc_fonts(self):
        return self._drawing.locale_fonts(self.asset_packs, self._drawing._TCFonts.PACK)

    def refresh_asset_fonts(self):
        """在线程中检查已安装字体并返回当前完整字体需求。"""
        if i18n.required_font_pack():
            return self.locale_fonts() is None
        if self.asset_packs is None or self._drawing.Image is None:
            return False
        with self._fonts_lock:
            profile = self.asset_font_pack()
            known = (
                profile == self._drawing._Fonts.ENHANCED
                or profile in self.asset_packs.descriptor_ids("font")
            )
            enhanced = (
                self.asset_packs.snapshot_value(profile, self._drawing._Fonts.decode_enhanced)
                if known
                else None
            )
            missing_profile = (
                known and profile != self._drawing._Fonts.ENHANCED and enhanced is None
            )
            if enhanced is None and profile != self._drawing._Fonts.ENHANCED:
                enhanced = self.asset_packs.snapshot_value(
                    self._drawing._Fonts.ENHANCED, self._drawing._Fonts.decode_enhanced
                )
            if not self._fonts_ready or enhanced is not self.fonts.enhanced:
                app = self.load_appearance()
                pr, pb = app.get("font_regular"), app.get("font_bold")
                self.fonts = self._drawing._Fonts(
                    self._user_dirs,
                    Path(pr) if pr else None,
                    Path(pb) if pb else None,
                    enhanced=enhanced,
                )
                self._fonts_ready = True
            return missing_profile or not self.fonts.has_pair

    def font_kind(self) -> str:
        """当前正文字体的来源。"""
        fonts = self.fonts
        if fonts is None:
            return "none"
        return fonts.slot_info("regular").get("origin", "none")

    @property
    def available(self) -> bool:
        return (
            self._drawing.Image is not None
            and self.fonts is not None
            and self.fonts.regular is not None
        )

    @staticmethod
    def _parse_footer(footer: str) -> tuple[str, list[str]]:
        """解析「平台：PC · warframe.market 紫卡」→ ("PC", ["warframe.market 紫卡"])"""
        plat, notes = "", []
        for seg in (footer or "").split("·"):
            seg = seg.strip()
            if not seg:
                continue
            if seg.startswith(("平台：", "平台:", "Platform:")):
                plat = seg.split("：", 1)[-1].split(":", 1)[-1].strip().upper()
            else:
                notes.append(seg)
        return plat, notes

    def _wrap_cached(
        self, text: str, font, max_w_px: float, *, strict: bool = False, trim_edges: bool = True
    ) -> list[str]:
        """_wrap 的**按渲染**结果缓存：同一 (字体, 文本, 宽度) 只折一次。

        双列规划（_plan_help_columns）与正文行构造会对同一段说明以同一
        预算各折一次 —— 90 行大卡上等于白付 90 次逐字折行。缓存字典在
        _render 开头重建（self._wrap_cache = {}），不跨渲染驻留、无全局
        强引用（热重载安全）。
        """
        cache = self._wrap_cache
        key = (id(font), text, max_w_px, trim_edges)
        segs = cache.get(key)
        if segs is None:
            segs = self._wrap(text, font, max_w_px, strict=strict, trim_edges=trim_edges)
            if len(cache) >= 4096:
                cache.clear()
            cache[key] = segs
        return segs

    @classmethod
    def _wrap(
        cls,
        text: str,
        font,
        max_w_px: float,
        *,
        prose: bool = False,
        strict: bool = False,
        trim_edges: bool = True,
        chip_width=None,
    ) -> list[str]:
        if not text:
            return [""]
        max_w = max_w_px * SS
        d = cls._drawing._measure_draw()
        separators, separator_min_fill = ("、·；，～。！？", 0.85) if prose else ("、·；，～", 0.5)
        basic = (
            chip_width is None
            and cls._drawing._LAYOUT_BASIC is not None
            and getattr(font, "layout_engine", None) == cls._drawing._LAYOUT_BASIC
        )

        def advance(unit: str) -> float:
            if len(unit) == 1:
                return cls._drawing._tlen(d, font, unit)
            if mark := _POL_MARK_RE.fullmatch(unit):
                return cls._drawing._pol_mark_px(font, mark.group(1))
            if _SEG_MARK_RE.fullmatch(unit):
                return 0.0
            return cls._drawing._tlen(d, font, unit)

        def width(s: str) -> float:
            if chip_width is not None:
                return chip_width(s) * SS
            return cls._drawing._inline_width(d, font, s)

        character_wrap = i18n.locale_spec().formatting.line_break == "character"

        def text_units(paragraph: str):
            for match in cls._drawing._WRAP_UNIT_RE.finditer(paragraph):
                unit = match.group()
                if (
                    len(unit) > 1
                    and not unit.startswith("⟦")
                    and (character_wrap or width(unit) > max_w)
                ):
                    yield from unit
                else:
                    yield unit

        def units(paragraph: str):
            start = 0
            if chip_width is not None:
                for match in cls._drawing._find_card_tokens(paragraph):
                    token = match.group()
                    if (
                        token not in cls._drawing._mark_chip_colors()
                        and not cls._drawing._token_style(token)[1]
                    ):
                        continue
                    yield from text_units(paragraph[start : match.start()])
                    if width(token) <= max_w:
                        yield token
                    else:
                        yield from text_units(token)
                    start = match.end()
            yield from text_units(paragraph[start:])

        out: list[str] = []
        active = ""
        for paragraph in text.split("\n"):
            if width(paragraph) <= max_w:
                parts = [paragraph]
            else:
                parts = []
                line = ""
                w_line = 0.0
                prev = ""
                for unit in units(paragraph):
                    w_try = w_line + advance(unit) if basic else width(line + unit)
                    if w_line > 0 and w_try > max_w:
                        sep = max((line.rfind(c) for c in separators), default=-1)
                        cut = len(line)
                        if (
                            sep > len(line) * separator_min_fill
                            and width(line[sep + 1 :] + unit) <= max_w
                        ):
                            cut = sep + 1
                        elif (
                            len(line) > len(prev)
                            and (unit in _NO_LINE_START or prev in ("(", "[", "<"))
                            and not prev.endswith("⟧")
                            and width(prev + unit) <= max_w
                        ):
                            # 把整词（或单个汉字）随标点移到下一行。
                            cut -= len(prev)
                        parts.append(line[:cut])
                        line = (line[cut:] + unit).lstrip(" ")
                        w_line = width(line)
                    else:
                        line += unit
                        w_line = w_try
                    prev = unit
                parts.append(line)
            for part in parts:
                if trim_edges:
                    part = part.strip(" ·、　") if out else part.rstrip(" ·、　")
                if not part:
                    continue
                prefix = active
                for mark in _SEG_MARK_RE.finditer(part):
                    active = "" if mark.group().startswith("⟦/") else mark.group()
                if _SEG_MARK_RE.sub("", part).strip():
                    out.append(prefix + part)
        return out or [""]

    def _draw_tent_blocks(
        self,
        d,
        blocks: list[list[str]],
        x0: float,
        y: float,
        h: float,
        avail_w: float,
        font,
        head_font,
        accent,
    ) -> None:
        """赏金卡底部的点位三块（小帐篷 A/B/C）：等宽圆角框横向排开。

        每块顶部是点位标题（主题色加粗、居中），下方纵排任务名（居中）：
        命中 :data:`_TENT_BLUE_TASKS` 的染蓝（用户指定的 4 条高亮任务），
        其余正文色。框配色沿用赏金档位框（TIER_FRAME_FILL/LINE），
        不引入新色系。
        """
        if not blocks:
            return
        gap = self._drawing._TENT_GAP * SS
        nb = len(blocks)
        bw = (avail_w - gap * (nb - 1)) / nb
        for bi, parts in enumerate(blocks):
            bx = x0 + bi * (bw + gap)
            d.rounded_rectangle(
                [bx, y, bx + bw, y + h],
                radius=10 * SS,
                fill=self._drawing.TIER_FRAME_FILL,
                outline=self._drawing.TIER_FRAME_LINE,
                width=1 * SS,
            )
            text_w = bw - 2 * self._drawing._TENT_PAD_X * SS
            head = self._drawing._fit_title(d, head_font, parts[0], text_w)
            _hb = d.textbbox((0, 0), head, font=head_font, anchor="la")
            d.text(
                (
                    bx + (bw - (_hb[2] - _hb[0])) / 2 - _hb[0],
                    y + self._drawing._TENT_PAD_TOP * SS - _hb[1],
                ),
                head,
                font=head_font,
                fill=accent,
            )
            ty = y + (self._drawing._TENT_PAD_TOP + self._drawing._TENT_HEAD_H) * SS
            for name in parts[1:]:
                color = self._drawing.BLUE if _is_fast_tent_task(name) else self._drawing.INK
                name = self._drawing._fit_title(d, font, name, text_w)
                _tb = d.textbbox((0, 0), name, font=font, anchor="la")
                d.text(
                    (bx + (bw - (_tb[2] - _tb[0])) / 2 - _tb[0], ty - _tb[1]),
                    name,
                    font=font,
                    fill=color,
                )
                ty += self._drawing._TENT_LINE_H * SS

    def _draw_task_rest(self, d, rest: str, x: float, y: float, font, max_w: float) -> None:
        """赏金「任务：**类型** **挑战名**」两段上色。

        维护者要求任务类型与挑战名各自有颜色（「任务类型现在像和后面文字是一块的」）。
        ★ 目标描述段已于 2026-10-02 整体移除（玩家反馈「任务描述没任何作用」），
        DE 三地区的纯描述行同时下线 —— 本行只剩类型 / 挑战名两段。

        结构由 ``formatters._oracle_task_lines`` 保证：**前两段不含 ASCII 空格**
        （名字里的空格被换成 NBSP），所以按空格切＝类型 / 挑战名。
        """
        parts = rest.split(" ", 2)
        self._draw_bounty_task(d, parts[0], parts[1] if len(parts) > 1 else "", x, y, font)

    def _draw_bounty_task(self, d, mission, challenge, x, y, font):
        if mission:
            d.text((x, y), mission, font=font, fill=self._drawing.MISSION_TYPE_COLOR)
            x += self._drawing._tlen(d, font, mission + " ")
        if challenge:
            d.text((x, y), challenge, font=font, fill=self._drawing.CHALLENGE_COLOR)

    def _draw_plain_cell(
        self, d, ci: int, cell: str, cx: float, y: float, font, fragments=None
    ) -> None:
        """_plain_body 表格单元格：指令列上色、说明列压暗。"""
        if not cell:
            return
        if ci != 0:
            d.text((cx, y), cell, font=font, fill=self._drawing.INK_FAINT)
            return
        if fragments is not None:
            for text, color in fragments:
                fill = self._drawing.GOLD_DIM if color is None else self._HELP_CMD_COLORS[color]
                d.text((cx, y), text, font=font, fill=fill)
                cx += self._drawing._tlen(d, font, text)
            return
        parts = cell.split(" / ")
        if len(parts) == 1:
            d.text((cx, y), cell, font=font, fill=self._drawing.GOLD_BRIGHT)
            return
        x = cx
        sep = " / "
        for i, p in enumerate(parts):
            col = self._HELP_CMD_COLORS[i % len(self._HELP_CMD_COLORS)]
            d.text((x, y), p, font=font, fill=col)
            x += self._drawing._tlen(d, font, p)  # ★ 记忆化：指令片段/分隔符重复测量归零
            if i < len(parts) - 1:
                d.text((x, y), sep, font=font, fill=self._drawing.GOLD_DIM)
                x += self._drawing._tlen(d, font, sep)

    def _draw_build_cells(self, d, row, x, y, font, header, x_right):
        columns = row["build_columns"]
        trait_table = row.get("trait_table")
        mod_table = not trait_table and columns != _BUILD_EQUIPMENT_COLUMNS
        numeric = _BUILD_NUMBER_COLUMNS if mod_table else ()
        if trait_table:
            colors = (self._drawing.INK,) + (self._drawing.INK_DIM,) * (len(columns) - 1)
        elif mod_table:
            colors = (
                self._drawing.INK_DIM,
                self._drawing.INK,
                self._drawing.INK_DIM,
                self._drawing.INK_DIM,
                self._drawing.INK_DIM,
                _mix(self._drawing.INK, self._drawing.CYAN, 0.3),
                self._drawing.INK_DIM,
            )
        else:
            colors = (self._drawing.INK_DIM, self._drawing.INK)
        for index, ((offset, width), parts) in enumerate(
            zip(columns, row["build_cells"], strict=True)
        ):
            for line, text in enumerate(parts):
                left = x + offset * SS
                if index in numeric:
                    left += max(0, (width - 4) * SS - self._drawing._inline_width(d, font, text))
                top = y + line * self._drawing.RH_CONT * SS
                color = self._drawing.INK_DIM if header or text == "—" else colors[index]
                if "⟦" in text:
                    self._draw_tokens(
                        d, text, left, top, font, color, min(x_right, x + (offset + width) * SS)
                    )
                else:
                    d.text((left, top), text, font=font, fill=color)

    def _draw_polarity_icon(self, d, key: str, x: float, y: float, font) -> float:
        """画一个极性小图标，返回推进宽度；图标缺失返回 0（文本照常）。"""
        img = self._drawing._polarity_icon(key)
        if img is None or not img.width:
            return 0.0
        size = int(getattr(font, "size", 30) * 1.1)
        size = max(12, min(size, 96))
        w = max(1, round(img.width * size / img.height))
        ck = (key, size)
        small = self._ICON_SCALED.get(ck)
        if small is None:
            small = img.getchannel("A").resize((w, size), self._drawing.Image.LANCZOS)
            if len(self._ICON_SCALED) > 64:
                self._ICON_SCALED.clear()
            self._ICON_SCALED[ck] = small
        canvas = getattr(d, "_image", None)  # 出图画布（RGB）
        if canvas is None:  # pragma: no cover - 兜底
            return 0.0
        left, top = int(x), int(y - 2 * SS)
        canvas.paste(self._drawing.INK, (left, top, left + w, top + size), small)
        return w + 7 * SS

    @staticmethod
    def _diamond(cx: float, cy: float, r: float):
        return [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)]

    def _cleanup(self, keep: int = 6):
        try:
            cards = sorted(self.cache_dir.glob("card_*.png"), key=lambda p: p.stat().st_mtime)
            for old in cards[:-keep]:
                old.unlink()
        except OSError:
            pass

    def sweep_stale_cards(self, max_age: float = 600.0) -> int:
        """删除超过 max_age 秒的旧卡片图（启动时调用），返回删除数。

        正常交付由 main 的延迟清理负责；清理任务在重载 / 重启时随实例消失，
        缓冲期内产生的图会留在缓存目录。按修改时间兜底：10 分钟远长于 120 秒
        上传缓冲，新旧实例重叠时也不会删到对方正在上传的图。
        """
        now = time.time()
        n = 0
        for card in self.cache_dir.glob("card_*.png"):
            try:
                if now - card.stat().st_mtime > max_age:
                    card.unlink()
                    n += 1
            except OSError:
                pass
        return n
