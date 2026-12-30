"""渲染器只取得白名单显示值。无宿主会话、原图、用户配置或任意属性查找。"""

from __future__ import annotations

from dataclasses import dataclass, replace

from .catalog import FIELDS, FIXED_PAGES
from .schema import require


@dataclass(frozen=True)
class Sheet:
    route: str
    lang: str
    title: str
    rows: tuple[dict, ...] = ()
    intro: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    footer: str = ""
    page: tuple[int, int] | None = None
    sample: bool = False

    def pages(self, layout):
        if not self.rows or self.route == "default":
            return (self,)
        limit = layout.get("page_size", 36 if self.route == "fissures" else 60)
        # 带编号的交易密语始终与同一页的挂单对应，市场只沿用原生翻页。
        if len(self.rows) <= limit or self.route in FIXED_PAGES or self.page:
            return (self,)
        require(len(self.rows) <= limit * 8, "card", "page_limit")
        total = (len(self.rows) + limit - 1) // limit
        return tuple(
            replace(self, rows=self.rows[i : i + limit], page=(i // limit + 1, total))
            for i in range(0, len(self.rows), limit)
        )

    def text(self):
        lines = [*self.intro]
        for row in self.rows:
            lines.append("· " + "　".join(row[k] for k in FIELDS[self.route] if row[k]))
        return lines + list(self.notes)


@dataclass(frozen=True)
class Binding:
    pack: object
    sheet: Sheet


def rows_for(route, raw):
    keys = FIELDS[route]
    require(bool(keys) and 0 < len(raw) <= 256, route, "records")
    values = []
    for data in raw:
        row = {}
        for k in keys:
            v = data.get(k)
            require(type(v) is str and len(v) <= 500, route, "value", k)
            row[k] = v.strip()
        for k in ("hard", "storm", "ingame"):
            if k in data:
                row[k] = data[k] is True
        if type(data.get("expires_at")) is int:
            row["expires_at"] = data["expires_at"]
        if route == "wm":
            require(row["price"].endswith("p") and bool(row["number"]), route, "price")
        if route == "natahgasa":
            require(row["offer"] and row["costs"], route, "costs")
        values.append(row)
    return tuple(values)
