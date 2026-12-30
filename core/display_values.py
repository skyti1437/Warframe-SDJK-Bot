"""上游记录和回复共用的倒计时、货币与遗物名称。"""

from __future__ import annotations

from . import i18n
from .game_terms import language_term
from .ui_messages import ui
from .worldstate.tiers import (
    TIER_CN,
    ERA_SLUGS as _RELIC_TIER_CN2EN,
    ERA_NAMES as _RELIC_TIER_EN2CN,
)


def _ended() -> str:
    return ui("time.ended")


def format_countdown(seconds: float, precision: str = "body") -> str:
    """倒计时一律向下取整。周期括注保留秒，源数据沿用 timeLeft 口径。"""
    if seconds <= 0:
        return _ended()
    spec = i18n.locale_spec()
    localized = spec.formatting.countdown == "localized"
    en = i18n.is_en()
    hours, rest = divmod(int(seconds), 3600)
    mins, secs = divmod(rest, 60)
    if precision == "source" or (precision == "seconds" and not (localized or en)):
        if hours:
            return f"{hours}h {mins}m"
        return f"{mins}m {secs}s" if mins else f"{secs}s"
    if precision == "seconds":
        values = (hours, mins, secs)
        return " ".join(f"{n}{u}" for n, u in zip(values, ("h", "m", "s")) if n) or "0s"
    if precision not in {"body", "compact"}:
        raise ValueError(precision)
    days, hour = divmod(hours, 24)
    keep_zero = not (localized or en)
    if days:
        if hour or keep_zero:
            return ui("time.days_and_hours", days=days, hours=hour)
        return ui("time.days", days=days)
    if hours:
        if localized and precision == "compact":
            if mins:
                return ui("time.compact_hours_and_minutes", hours=hours, minutes=mins)
            return ui("time.compact_hours", hours=hours)
        if mins or keep_zero:
            return ui("time.hours_and_minutes", hours=hours, minutes=mins)
        return ui("time.hours", hours=hours)
    if localized and precision == "compact" and mins:
        return ui("time.compact_minutes", minutes=mins)
    return ui("time.minutes", minutes=mins) if mins else ui("time.under_minute")


def tier_cn(tier: str) -> str:
    if i18n.uses_tc_pack() and tier:
        code = _RELIC_TIER_CN2EN.get(tier, tier)
        code = "OMNI" if code.casefold() == "omnia" else code.upper()
        return language_term(f"/Lotus/Language/Relics/Era_{code}").display()
    if i18n.is_en():
        return tier
    return TIER_CN.get(tier, tier)


# ---------------------------------------------------------------------------
# 商人与兑换
# ---------------------------------------------------------------------------


def format_currency(kind: str, amount, style: str = "full") -> str:
    """正文用完整币名，窄列按语言和币种缩短单位。"""
    if style not in {"compact", "full", "alert"}:
        raise ValueError(style)
    if kind == "ducats":
        if style == "full":
            if i18n.uses_tc_pack():
                return f"{amount} {language_term('/Lotus/Language/Items/PrimeBucks').text}"
            return ui("baro.predict_ducats", amount=amount)
        return ui("currency.ducats_compact", amount=amount)
    if kind != "credits":
        raise ValueError(kind)
    try:
        credits = int(amount)
    except (TypeError, ValueError):
        return ui("baro.credits_unknown")
    if style == "full":
        return ui("reward.credits", amount=f"{credits:,}")
    spec = i18n.locale_spec()
    if spec.formatting.currency == "compact-wan":
        if credits >= 10000:
            value = f"{credits / 10000:.1f}".rstrip("0").rstrip(".")
            return ui(
                "currency.alert_wan" if style == "alert" else "currency.credits_wan_compact",
                amount=value,
            )
        return ui("reward.credits", amount=credits)
    if i18n.locale_view():
        return ui("reward.credits", amount=f"{credits:,}")
    if i18n.is_en() and credits >= 1000:
        value = f"{credits / 1000:.1f}".rstrip("0").rstrip(".")
        return ui("currency.alert_k" if style == "alert" else "currency.credits_k", amount=value)
    if credits >= 10000:
        value = f"{credits / 10000:.1f}".rstrip("0").rstrip(".")
        return ui("baro.credits_wan", value=value)
    return ui("baro.credits_exact", value=credits)


# /Lotus/Language/Relics/Category_Omni 在客户端对应 Eterna，冻结包未收录该参数。
_TC_RELIC_ETERNA = "永恆"


def relic_asset_name(era: str, category: str) -> str:
    """由 DE 遗物身份绑定官方纪元与遗物模板。"""
    key = "/Lotus/Language/Relics/VoidProjectionName"
    english = " ".join((era, category, "Relic"))
    locale = i18n.current_lang()
    tier = _RELIC_TIER_EN2CN.get(era, era) if locale == "zh" else tier_cn(era)
    code = category
    if era == "Requiem" and category == "Eterna":
        code = {"zh": "永恒", "tc": _TC_RELIC_ETERNA}.get(locale, category)
    result = language_term(key, parameters={"ERA": tier, "CATEGORY": code})
    if result.resolved_locale == locale:
        return result.text
    if locale == "zh":
        return " ".join((tier, code, "遗物"))
    return language_term(
        key, "en", parameters={"ERA": era, "CATEGORY": category}, official_en=english
    ).display()
