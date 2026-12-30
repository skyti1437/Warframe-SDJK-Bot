"""轮换页的 Wikitext 解析，不发起请求。"""

from __future__ import annotations

import re


class WikiTables:
    @staticmethod
    def parse_wiki_valence(html: str) -> dict:
        """从 wiki「Reset」页 HTML 提取 Current Valence Bonuses。

        返回 {"tenet": {英文名: (元素, 百分比)}, "coda_batch": "A"/"B",
        "coda": {英文名: (元素, 百分比)}}。页面同时给出
        「Eleanor is selling Batch X weapons」的当前批标注。
        """
        txt = re.sub(r"<[^>]+>", "|", html)
        txt = txt.replace("&nbsp;", " ")
        txt = re.sub(r"\|+", "|", txt)
        # ★ 安全审查（2026-09-18）：原写法 `(?:\s*\|)+\s*` 是「重复里嵌重复」
        #   （\s* 在 + 里），属于灾难性回溯的典型形态 —— 输入是抓来的 wiki
        #   页面，虽然来源可信，但没必要留这种模式。[\s|]+ 与它语义等价。
        pat = re.compile(
            r"((?:Dual )?Coda \w+|Tenet \w+)[\s|]+"
            r"(Magnetic|Impact|Toxin|Cold|Heat|Electricity|Radiation)"
            r"[\s|]+([\d.]+)%"
        )
        tenet: dict[str, tuple[str, float]] = {}
        coda: dict[str, tuple[str, float]] = {}
        for name, elem, pct in pat.findall(txt):
            val = (elem, float(pct))
            if name.startswith("Tenet"):
                tenet[name] = val
            else:
                coda[name] = val
        # 批次判定优先用 valence 表头「Weapon (Batch B)」——页面同时渲染
        # A/B 两个倒计时模板（"is selling Batch A … until Batch B" 两个都在
        # HTML 里，靠脚本二选一显示），取第一个匹配会判错批
        m = re.search(r"Weapon\s*\(\s*Batch\s*(\w+)\s*\)", txt) or re.search(
            r"is selling[\s|]*Batch[\s|]*(\w+)", txt
        )
        return {"tenet": tenet, "coda_batch": m.group(1) if m else "", "coda": coda}

    # ★ 2026-10-15：**源页 wikitext** 解析（Coda_Weapons / Tenet_Weapons ``?action=raw``）。
    #   与上面的 ``parse_wiki_valence``（Reset **渲染页**）相对：渲染页那两张表是
    #   ``{{#lst:}}`` 跨页嵌入、走 MediaWiki **解析缓存**，换批当天会吐**旧表**
    #   （2026-10-15 事故：对齐到 00:05 的刷新抓到上一批，anchor 反解成 1、整轮
    #   数据钉死）；源页是真源、**无解析缓存**，且 A/B 两批**同页全量**。
    @staticmethod
    def _wt_plain(cell: str) -> str:
        """wikitext 单元格 → 纯文本（模板壳由 ``_weapon_row_wt`` 再剥）。"""
        import html as _h

        txt = re.sub(r"<[^>]+>", " ", cell)
        return re.sub(r"\s+", " ", _h.unescape(txt)).strip()

    @classmethod
    def _weapon_row_wt(cls, row: str) -> dict:
        """源页数据行 → ``{en, element, bonus}``。

        行形如 ``<tr><td>Coda Hema</td><td>{{D|Magnetic}}</td>
        <td>{{ValenceBonusPercentageColor|34.2}}</td></tr>``；Tenet 页名字带
        ``{{Weapon|Tenet Ferrox}}`` 壳。
        """
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        out = {"en": "", "element": "", "bonus": None}
        if cells:
            m = re.search(r"\{\{\s*Weapon\s*\|\s*([^}|]+?)\s*\}\}", cells[0])
            out["en"] = m.group(1) if m else cls._wt_plain(cells[0])
        if len(cells) > 1:
            m = re.search(r"\{\{\s*D\s*\|\s*([^}|]+?)\s*\}\}", cells[1])
            out["element"] = m.group(1) if m else cls._wt_plain(cells[1])
        if len(cells) > 2:
            m = re.search(r"ValenceBonusPercentageColor\s*\|([^}|]*)", cells[2])
            number = m.group(1).strip() if m else cls._wt_plain(cells[2]).removesuffix("%").strip()
            out["bonus"] = float(number) if re.fullmatch(r"\d+(?:\.\d+)?", number) else None
        return out

    @classmethod
    def parse_wikitext(cls, src: str) -> dict:
        """解析 Coda Weapons / Tenet Weapons 源页的 wikitext（真源，无解析缓存）。

        ``?action=raw`` 的响应是 ``<pre>`` 包裹、实体转义过的 wikitext ⇒ 先
        ``html.unescape``。返回 ``{"coda": {1: [{en,element,bonus}…], 2: […]},
        "tenet": [ … ]}`` —— coda 的键是**批次号**（1=A、2=B），两批同页全量。
        """
        import html as _h

        src = _h.unescape(src)
        res: dict = {"coda": {}, "tenet": []}
        for tm in re.finditer(r"<table[^>]*>", src):
            start = tm.end()
            end = src.find("</table>", start)
            if end < 0:
                continue
            rows = re.findall(r"<tr[^>]*>(.*?)</tr>", src[start:end], re.S)
            heads = [r for r in rows if "<th" in r]  # 表头行（<th>）
            data = [r for r in rows if len(re.findall(r"<td", r)) >= 3]
            if not heads or not data:
                continue
            head = re.sub(r"<[^>]+>", " ", heads[0])
            head = re.sub(r"\s+", " ", _h.unescape(head)).strip()
            mb = re.match(r"Weapon\s*\(Batch\s*([AB])\)", head, re.I)
            if mb:
                res["coda"][{"A": 1, "B": 2}[mb.group(1).upper()]] = [
                    cls._weapon_row_wt(r) for r in data
                ]
                continue
            if head.lower().startswith("weapon"):  # 无批次后缀 = Tenet（Ergo Glast）
                items = [cls._weapon_row_wt(r) for r in data]
                items = [it for it in items if (it["en"] or "").lower().startswith("tenet")]
                if items:
                    res["tenet"] = items
        return res
