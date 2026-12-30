# -*- coding: utf-8 -*-
"""插件文案目录与受信外包的具名模板校验。"""

from __future__ import annotations

import re
from string import Formatter
from types import MappingProxyType

from . import i18n
from .messages import catalog as _catalog

_MESSAGES = _catalog()
# 三语均有内置文案。旧版协议 2 语言包装载时仍校验其原有必填消息。
_BUILTIN_MESSAGES = {
    "fissure.settings_pending": (
        "会话设置尚未就绪，请稍后刷新裂隙卡。",
        "Chat settings are not ready. Refresh the fissure card in a moment.",
        "會話設定尚未就緒，請稍後重新整理裂縫卡。",
    ),
    "push.saved_paused": (
        "订阅 #{sid} 已保存，当前暂停推送。{reason}",
        "Subscription #{sid} was saved. Notifications are paused. {reason}",
        "訂閱 #{sid} 已儲存，目前暫停推播。{reason}",
    ),
    "push.profile_unavailable": (
        "无法确认当前会话有权使用插件，已暂停推送。请检查 AstrBot 的会话配置。",
        "Notifications are paused. Check that the plugin is enabled in this chat’s AstrBot profile.",
        "無法確認目前對話有權使用外掛，已暫停推播。請檢查 AstrBot 的對話設定。",
    ),
    "push.qq_waiting": (
        "请先在目标 QQ 群 @机器人 发一次「帮助」，让机器人识别群聊后恢复推送。",
        "Mention the bot and send wfhelp in the target QQ group so it can identify the group and resume notifications.",
        "請先在目標 QQ 群組 @機器人 傳送一次「幫助」，讓機器人辨識群組後恢復推播。",
    ),
    "push.replies_only": (
        "当前通道仅支持被动回复，不能主动发送订阅通知或早报。",
        "This channel supports replies only. It cannot send subscription alerts or daily briefings.",
        "目前的頻道僅支援被動回覆，無法主動傳送訂閱通知或早報。",
    ),
    "push.disabled": (
        "插件推送已关闭。请管理员开启「启用已授权的订阅推送」并重载插件。",
        "Notifications are off. Ask an administrator to enable authorized notifications and reload the plugin.",
        "外掛推播已關閉。請管理員開啟「啟用已授權的訂閱推播」並重新載入外掛。",
    ),
    "push.reload": (
        "推送设置已保存，需管理员重载插件后才能生效。",
        "Notification settings were saved. An administrator must reload the plugin to activate them.",
        "推播設定已儲存，請管理員重新載入外掛才會生效。",
    ),
    # 使用新键，已安装语言包的旧模板仍可通过参数校验。
    "rotation.coda_countdown": (
        "◆ 距换批：{remaining}",
        "◆ Next batch: {remaining}",
        "◆ 下批輪替：{remaining}",
    ),
    "rotation.tenet_countdown": (
        "◆ 距元素加成重生成：{remaining}｜每 {days} 天一次",
        "◆ Element bonuses regenerate: {remaining} ｜ Every {days} days",
        "◆ 元素效價更新：{remaining}｜每 {days} 天一次",
    ),
    "cycles.minutes_seconds": (
        "{minutes}分{seconds}秒",
        "{minutes}m {seconds}s",
        "{minutes} 分 {seconds} 秒",
    ),
    "cycles.seconds": ("{seconds}秒", "{seconds}s", "{seconds} 秒"),
    "bounty.fornax": ("熔城（熔城联盟）", "Fornax (Fornax Alliance)", "焚市（焚市聯盟）"),
    "bounty.docks": ("万生巢 90-BF", "Manifold 90-BF", "生成場 90-BF"),
    "bounty.junkyard": ("长者锈园", "Elder Rustgarden", "長老鏽苑"),
    "bounty.casino": ("终绽休息室", "Lastbloom Lounge", "末花貴賓室"),
    "bounty.direct": ("路线 1（直进）", "Route 1 (Direct)", "路線 1（直進）"),
    "bounty.via": ("路线 2（串图）", "Route 2 (Via another hub)", "路線 2（串圖）"),
    "bounty.both": ("路线 1 / 2", "Route 1 / 2", "路線 1 / 2"),
    "bounty.route_note": (
        "※ DE 当前存在串图现象，终绽赏金可能随进入路线变化。",
        "※ Due to a known DE issue, Lastbloom bounties may vary by entry route.",
        "※ DE 目前存在串圖現象，末花賞金可能隨進入路線變化。",
    ),
    "api.source_community_ws": ("社区世界状态", "Community world state", "社群世界狀態"),
    "api.de_worldstate_denied": (
        "DE 数据源拒绝访问（HTTP 403）。",
        "A DE data source denied access (HTTP 403).",
        "DE 資料源拒絕存取（HTTP 403）。",
    ),
    "api.community_snapshot_expired": (
        "社区世界状态快照已过期，请稍后再试。",
        "The community world state snapshot has expired. Please try again later.",
        "社群世界狀態快照已過期，請稍後再試。",
    ),
    "api.community_snapshot_future": (
        "社区世界状态快照的时间超前，请稍后再试。",
        "The community world state snapshot is dated in the future. Please try again later.",
        "社群世界狀態快照的時間超前，請稍後再試。",
    ),
    "vision.budget_exhausted": (
        "视觉调用次数已达上限，请稍后再试。",
        "The vision call limit has been reached. Please try again shortly.",
        "視覺呼叫次數已達上限，請稍後再試。",
    ),
    "subscription.missing_owner": (
        "无法确认发送者，未创建订阅。",
        "The sender could not be identified. No subscription was created.",
        "無法確認發送者，未建立訂閱。",
    ),
    "subscription.duration_zero": (
        "订阅时长须大于 0，不能为 0",
        "Subscription duration must be greater than 0",
        "訂閱時長須大於 0，不能為 0",
    ),
    "subscription.duration_zero_fix": (
        "请填写正时长（如 2小时 / 3天），或省略时长表示单次命中后取消",
        "Use a positive duration (e.g. 2h / 3d), or omit it for a one-shot alert",
        "請填寫正時長（如 2小時 / 3天），或省略時長表示單次命中後取消",
    ),
    "subscription.receipt_cancel": (
        "· 仅取消这条　{command} #{sid}",
        "· Cancel this watch　{command} #{sid}",
        "· 僅取消這條　{command} #{sid}",
    ),
    "subscription.help_cancel_id": (
        "· 按编号取消　{command} #编号（只取消对应的一条）",
        "· Cancel one　{command} #ID (use the 8 chars on the receipt)",
        "· 依編號取消　{command} #編號（只取消對應的一條）",
    ),
    "subscription.cancel_id_invalid": (
        "订阅编号格式不正确，未取消任何订阅",
        "Invalid watch ID. Nothing was cancelled.",
        "訂閱編號格式不正確，未取消任何訂閱",
    ),
    "subscription.cancel_id_not_found": (
        "未找到可取消的唯一订阅，请核对当前会话和回执编号。",
        "No single watch you can cancel here. Check the conversation and receipt.",
        "找不到可取消的唯一訂閱，請核對目前會話與回執編號。",
    ),
    "subscription.cancel_id_done": (
        "◆ 已取消订阅　{sid}",
        "◆ Watch cancelled　{sid}",
        "◆ 已取消訂閱　{sid}",
    ),
    "natahgasa.vendor": ("娜塔喀萨", "Natahgasa", "娜塔咖薩"),
    "natahgasa.week_title": ("{vendor}周商店", "{vendor} Weekly Shop", "{vendor}週商店"),
    "natahgasa.stale_suffix": (
        "（上期 · 等待本周更新）",
        " (Previous Week · Awaiting Update)",
        "（上期 · 等待本週更新）",
    ),
    "natahgasa.pending_suffix": (
        "（等待本周更新）",
        " (Awaiting Update)",
        "（等待本週更新）",
    ),
    "natahgasa.count": (
        "◆ 本周货单：{v1} 件",
        "◆ This week's wares: {v1} items",
        "◆ 本週貨單：{v1} 件",
    ),
    "natahgasa.stale_count": (
        "◆ 上期货单：{v1} 件（已过期，等待本周更新）",
        "◆ Previous week's wares: {v1} items (expired, awaiting update)",
        "◆ 上期貨單：{v1} 件（已過期，等待本週更新）",
    ),
    "natahgasa.updated": ("｜更新时间 {when}", " ｜ Updated {when}", "｜更新時間 {when}"),
    "natahgasa.refresh": (
        "｜下次刷新 {remaining}",
        " ｜ Next reset {remaining}",
        "｜下次刷新 {remaining}",
    ),
    "natahgasa.when_parens": ("（{when}）", " ({when})", "（{when}）"),
    "natahgasa.inventory": ("◆ 货单", "◆ Wares", "◆ 貨單"),
    "natahgasa.stale_inventory": (
        "◆ 上期货单（仅供参考，未自动顺延）",
        "◆ Previous Week's Wares (expired; not carried over)",
        "◆ 上期貨單（僅供參考，未自動順延）",
    ),
    "natahgasa.columns": ("　商品　材料消耗", "　Item　Resource Cost", "　商品　材料消耗"),
    "natahgasa.weekly_limit": (" 周限{limit}", " limit {limit}/wk", " 週限{limit}"),
    "natahgasa.personal_remaining": (" 余{remaining}", " {remaining} left", " 餘{remaining}"),
    "natahgasa.snapshot_note": (
        "※ 熔城联盟 5 级解锁。每周一 00:00 UTC 轮换。发「娜塔喀萨 刷新」更新货单",
        '※ Fornax Alliance Rank 5. Resets Monday at 00:00 UTC. Send "natahgasa refresh" to update.',
        "※ 焚市聯盟 5 級解鎖。每週一 00:00 UTC 輪換。傳「娜塔咖薩 刷新」更新貨單",
    ),
    "natahgasa.stale_note": (
        "※ ⚠ 当前展示为上期过期缓存（按周一 00:00 UTC 划周，不自动顺延）；待社区快照或英文 Wiki 更新后发「娜塔喀萨 刷新」获取本周货单",
        '※ ⚠ Showing previous week\'s expired cache (weekly reset Monday 00:00 UTC; never carried over); send "natahgasa refresh" once updated',
        "※ ⚠ 目前顯示為上期過期快取（按週一 00:00 UTC 劃週，不自動順延）；待社群快照或英文 Wiki 更新後傳「娜塔咖薩 刷新」取得本週貨單",
    ),
    "natahgasa.pending_status": (
        "◆ 状态：本周货单等待更新，暂未获取到有效快照",
        "◆ Status: This week's wares are awaiting update; no valid snapshot yet",
        "◆ 狀態：本週貨單等待更新，暫未取得有效快照",
    ),
    "natahgasa.pending_note": (
        "※ 每周一 00:00 UTC 轮换（熔城联盟 5 级解锁）；货单以英文 Wiki《Natahgasa》Wares 更新日期为准，可发「娜塔喀萨 刷新」重试",
        '※ Rotates every Monday 00:00 UTC (Fornax Alliance Rank 5); verified by the update date on the English Wiki Natahgasa Wares section; send "natahgasa refresh" to retry',
        "※ 每週一 00:00 UTC 輪換（焚市聯盟 5 級解鎖）；貨單以英文 Wiki《Natahgasa》Wares 更新日期為準，可傳「娜塔咖薩 刷新」重試",
    ),
    "subscription.group_limit_fix": (
        "请用「蹲 {event} 取消」清理自己的订阅，或请管理员清理已无用的订阅。",
        'Use "subscribe {event} cancel" to remove your own watch, or ask an admin to remove unused watches.',
        "請用「蹲 {event} 取消」清理自己的訂閱，或請管理員清理已無用的訂閱。",
    ),
    "subscription.owner_limit": (
        "你在本群的蹲订阅已达上限（{limit} 条）",
        "You have reached your watch subscription limit in this group ({limit}).",
        "你在本群的蹲訂閱已達上限（{limit} 條）",
    ),
    "subscription.updated": (
        "◆ 已更新订阅 #{sid}｜{event}｜{duration}",
        "◆ Updated subscription #{sid}｜{event}｜{duration}",
        "◆ 已更新訂閱 #{sid}｜{event}｜{duration}",
    ),
    "ocr.setup.unsupported": (
        "自动部署支持 Linux x86_64 和 ARM64（glibc 2.28+）、Windows x86_64、macOS 14+ Apple Silicon，均需 64 位 CPython 3.12。当前平台请展开下方「高级」手动填写环境路径。",
        "Automatic setup requires 64-bit CPython 3.12 on Linux x86_64 or ARM64 (glibc 2.28+), Windows x86_64, or macOS 14+ on Apple Silicon. On this platform, open Advanced below and enter your environment paths.",
        "自動部署支援 Linux x86_64 與 ARM64（glibc 2.28+）、Windows x86_64、macOS 14+ Apple Silicon，皆需 64 位 CPython 3.12。目前平台請展開下方「進階」手動填寫環境路徑。",
    ),
    "engine.install_hint": (
        "请管理员前往运维面板「伤害引擎」安装并启用独立 Rust 引擎，或配置远程引擎地址，再到「指令开关」开启此功能。",
        "Ask an administrator to install and enable the standalone Rust engine or configure a remote engine URL in the Damage Engine panel, then enable this command in Command Switches.",
        "請管理員前往管理面板「傷害引擎」安裝並啟用獨立 Rust 引擎，或設定遠端引擎網址，再到「指令開關」啟用此功能。",
    ),
    "scan.help.engine_target": (
        "· 示例　识卡伤害 C系 120级",
        "· Example　scandamage Corpus lv120",
        "· 範例　識卡傷害 Corpus 120級",
    ),
    "scan.panel.conditional_effects": (
        "面板核验只计常驻加成，已识别的 MOD 还有条件效果。",
        "The panel check uses permanent bonuses. Some identified mods also have conditional effects.",
        "面板核驗只計常駐加成，已辨識的 MOD 還有條件效果。",
    ),
    "damage.help.engine_example": (
        "伤害 布莱顿 Prime 膛线 标准靶",
        "damage Braton Prime Serration benchmark",
        "傷害計算 卡拉克 膛線",
    ),
    "damage.help.engine_rifle": (
        "· 步枪　伤害 布莱顿 Prime 膛线 标准靶",
        "· Rifle　damage Braton Prime Serration benchmark",
        "· 步槍　傷害計算 卡拉克 膛線",
    ),
    "damage.help.engine_equipment": (
        "· 赋能和 MOD 可指定等级，灵化进化可用编号。",
        "· Specify ranks for Arcanes and mods, and use codes to select Incarnon evolutions.",
        "· 賦能與 MOD 可指定等級，靈化進化可用編號。",
    ),
    "engine.unsupported_options": (
        "独立引擎暂不支持这组手填加成或战斗条件。请调整配装或靶标参数后重试。",
        "The standalone engine does not support these bonuses or combat conditions. Adjust the loadout or target and try again.",
        "獨立引擎暫不支援這組手填加成或戰鬥條件。請調整配裝或靶標參數後再試。",
    ),
    "scan.equipment.name": ("装备　{name}", "Equipment　{name}", "裝備　{name}"),
    "scan.text.usage": (
        "也可直接发送「识卡 装备名、MOD、赋能、进化名或面板词条」。",
        "You can also type scan followed by equipment, mod, arcane, evolution or stat names.",
        "也可直接輸入「識卡 裝備名、MOD、賦能、進化名或面板屬性」。",
    ),
    "scan.text.title": ("配卡词条识别", "Loadout terms", "配裝詞條辨識"),
    "scan.text.too_long": (
        "请分开发送，每次最多 {count} 个词。",
        "Split the text into groups of up to {count} words.",
        "請分開傳送，每次最多 {count} 個詞。",
    ),
    "scan.panel_invalid.unit": (
        "{field}的单位与面板属性不符",
        "The unit does not match the {field} stat.",
        "{field}的單位與面板屬性不符",
    ),
    "scan.panel_invalid.shape": (
        "{field}混入了多个属性或嵌套读数",
        "The {field} row contains multiple stats or nested values.",
        "{field}混入了多個屬性或巢狀讀值",
    ),
    "scan.quality.equipment_stats_missing": (
        "已识别装备，缺少对应的武器基础面板，无法复算伤害",
        "Equipment identified. Damage calculation requires a matching weapon stat profile.",
        "已辨識裝備，缺少對應的武器基礎面板，無法重算傷害",
    ),
    "scan.quality.mod_stats_missing": (
        "已识别 MOD，当前伤害库缺少该卡的装备规则或效果",
        "Mod identified. Its mounting rules or effects are missing from the damage catalog.",
        "已辨識 MOD，目前傷害資料缺少此卡的裝備規則或效果",
    ),
    "scan.quality.evolution_unconfirmed": (
        "应感进化选项与武器、层级或面板不符，请核对进化名称",
        "Check the Incarnon evolution name against this weapon, tier and stat panel.",
        "請核對應感進化名稱是否與這件武器、層級及面板相符",
    ),
    "scan.evolution.selected": ("进化　{options}", "Evolution　{options}", "進化　{options}"),
    "market.group_buy_invalid": (
        "合购清单中的每件物品都需要名称和正整数数量。",
        "Each group buy item needs a name and a positive whole quantity.",
        "合購清單中的每件物品都需要名稱和正整數數量。",
    ),
    "riven.ocr.possible_weapon": (
        "疑似目标武器：{candidates}。{count} 条词条数值均与倾向 {disposition} 的范围吻合，请核对卡面名称。",
        "Possible weapon: {candidates}. All {count} stat values fit disposition {disposition}. Please confirm the name on the card.",
        "疑似目標武器：{candidates}。{count} 條屬性數值均符合傾向 {disposition} 的範圍，請核對卡面名稱。",
    ),
    "calendar.season_only": ("◆ 本季：{season}季", "◆ Season: {season}", "◆ 本季：{season}"),
    "calendar.month_day": ("{month}月{day}日", "{month} {day}", "{month}月{day}日"),
    "riven.traits.reference_drivers": (
        "· 参考配装 · {drivers}",
        "· Reference build · {drivers}",
        "· 參考配裝 · {drivers}",
    ),
    "riven.traits.duplicate_crit_loss": (
        "※ {name}只复制一阶黄暴。暴击率超过 100% 后，部分黄暴升为橙暴，可复制的命中变少。",
        "※ {name} repeats only yellow crits. Above 100% crit chance, some turn orange and lose the extra hit.",
        "※ {name}只複製一階黃暴。暴擊機率超過 100% 後，部分黃暴升為橙暴，可複製的命中變少。",
    ),
    "riven.traits.noncrit_evolution": (
        "{name} {choice}（非暴击有 50% 几率增伤 2000%）",
        "{name} {choice} (50% chance for +2000% damage on non-crits)",
        "{name} {choice}（非暴擊有 50% 機率增傷 2000%）",
    ),
    "riven.traits.noncrit_loss": (
        "※ 暴击率越高，能触发进化增伤的非暴击命中越少。",
        "※ Higher crit chance leaves fewer non-critical hits that can trigger the evolution bonus.",
        "※ 暴擊機率越高，能觸發進化增傷的非暴擊命中越少。",
    ),
    "riven.traits.heat_mods": ("火焰 MOD ×{count}", "Heat mods ×{count}", "火焰 MOD ×{count}"),
    "riven.traits.heat_damage": ("火焰伤害", "Heat damage", "火焰傷害"),
    "riven.traits.influence_spread": (
        "电击触发可扩散元素异常",
        "Electric procs can spread elemental status",
        "電擊觸發可擴散元素異常",
    ),
    "riven.traits.short_status_ticks": (
        "※ 缩短触发持续时间会减少持续伤害跳数。火焰触发若不足 1 秒，连首跳也会失去。",
        "※ Shorter status duration cuts damage ticks. A Heat proc lasting less than 1 s misses its first tick.",
        "※ 縮短狀態持續時間會減少持續傷害次數。火焰觸發若不足 1 秒，連首次持續傷害也會失去。",
    ),
    "language.pack_install_guide": (
        "请在管理面板的语言包区恢复「{language}」。",
        "Restore {language} under Language Packs in the admin panel.",
        "請在管理面板的語言包區恢復「{language}」。",
    ),
    "font.pack_missing": (
        "缺少卡片字体，已用原语言显示文字。可在管理面板恢复字体包。",
        "Card fonts are missing. Showing text in the selected language. Restore the font pack in the admin panel.",
        "缺少卡片字型，已用原語言顯示文字。可在管理面板恢復字型包。",
    ),
    "font.pack_invalid": (
        "卡片字体校验失败，已用原语言显示文字。可在管理面板重新安装字体包。",
        "Card font verification failed. Showing text in the selected language. Reinstall the font pack in the admin panel.",
        "卡片字型驗證失敗，已用原語言顯示文字。可在管理面板重新安裝字型包。",
    ),
    "font.pack_coverage": (
        "字体缺少卡片所需字形，已用原语言显示文字。",
        "The font lacks glyphs for this card. Showing text in the selected language.",
        "字型缺少卡片所需字形，已用原語言顯示文字。",
    ),
    "admin.word.language": ("语言", "language", "語言"),
    "admin.word.reset": ("默认", "default", "預設"),
    "time.hours": ("{hours}小时", "{hours}h", "{hours} 小時"),
    "time.days": ("{days}天", "{days}d", "{days} 天"),
    "time.compact_hours": ("{hours}小时", "{hours}h", "{hours}時"),
    "time.compact_minutes": ("{minutes}分", "{minutes}m", "{minutes}分"),
    "time.compact_hours_and_minutes": (
        "{hours}小时{minutes}分",
        "{hours}h {minutes}m",
        "{hours}時 {minutes}分",
    ),
    "time.arrives_in": ("{duration} 后抵达", "in {duration}", "{duration}後抵達"),
    "tenet.vendor_note.full": (
        "可在中继站找 {vendor} 用 {currency} 兑换，无需声望。",
        "Exchange {currency} with {vendor} at a relay. No Standing is required.",
        "可在中繼站向 {vendor} 用 {currency} 兌換，無須聲望。",
    ),
    "currency.ducats_compact": ("{amount}杜", "{amount} Ducats", "{amount} 杜卡德"),
    "currency.alert_k": ("{amount}千现金", "{amount}K cr", "{amount}千現金"),
    "currency.alert_wan": ("{amount}万现金", "{amount}0K cr", "{amount}萬現金"),
    "currency.credits_k": ("{amount}千现金", "{amount}k Credits", "{amount} 千現金"),
    "currency.credits_wan_compact": (
        "{amount}万现金",
        "{amount}0k Credits",
        "{amount} 萬現金",
    ),
    "currency.qty_wan": ("{amount}万", "{amount}0K", "{amount}萬"),
    "currency.qty_k": ("{amount}千", "{amount}K", "{amount}千"),
    "baro.forecast_hint.tc_command": (
        "※ 下期预测：奸商 预测（Wiki 记录 {value_1} 次）",
        "※ Next visit: baro predict ({value_1} Wiki records)",
        "※ 下期預測：虛空商人 預測（Wiki 記錄 {value_1} 次）",
    ),
    "baro.predict_row_compact": (
        "　上次 {last} ｜ 已隔 {silent} 次（平均 {gap}）｜ 回归度 {score}",
        "　Last {last} ｜ {silent} visits since (avg. {gap}) ｜ Return score {score}",
        "　上次 {last} ｜ 已隔 {silent} 次（平均 {gap}）｜ 回歸度 {score}",
    ),
    "baro.predict_compact_note": (
        "※ 非官方预测。回归度 = 缺席次数 ÷ 平均上架间隔，越接近 1 越可能回归。",
        "※ Unofficial forecast. Return score = missed visits ÷ average listing gap. Closer to 1 means more likely to return.",
        "※ 非官方預測。回歸度 = 缺席次數 ÷ 平均上架間隔，越接近 1 越可能回歸。",
    ),
    "rank.overview_price_note": (
        "※ 真实成交：当前取近 48 小时中位价，上期取前一 48 小时。挂单用「wm 物品名」。",
        "※ Completed trades. Current and previous medians cover consecutive 48h periods. For listings, use wm <item>.",
        "※ 實際成交：目前取近 48 小時中位價，上期取前一個 48 小時。掛單請用「wm 物品名」。",
    ),
    "rank.list_price_note": (
        "※ 真实成交：当前和上期各取 48 小时中位价，MOD 按 0 级统计。",
        "※ Completed trades. Current and previous medians cover 48h each. MODs count at rank 0.",
        "※ 實際成交：目前和上期各取 48 小時中位價，MOD 以 0 級成交統計。",
    ),
    "rank.compact_leader": (
        "◆ 榜首：{v1}｜{v2}",
        "◆ Top: {v1}｜{v2}",
        "◆ 第一名：{v1}｜{v2}",
    ),
    "rank.compact_list_heading": (
        "◆ 前 {v1} 名",
        "◆ Top {v1}",
        "◆ 前 {v1} 名",
    ),
    "relic_open.compact_drops": (
        "◆ 各纪元可刷遗物：",
        "◆ Farmable relics by era: ",
        "◆ 各紀元可刷遺物：",
    ),
    "valence.choose_element": (
        "◆ 元素：{elements}（任选一种）",
        "◆ Element: {elements} (choose one)",
        "◆ 元素：{elements}（擇一）",
    ),
    "rank.trade_threshold": (
        "※ 近 48 小时至少成交 {count} 笔才入榜。",
        "※ Rankings require at least {count} trades in the past 48h.",
        "※ 近 48 小時至少成交 {count} 筆才列入排行。",
    ),
    "relic_open.compact_order": (
        "※ 同纪元无尽优先。无尽每轮可开遗物，第 5 / 10 轮另送遗物。只开一两把可选速刷。",
        "※ Endless comes first within each era. Open a relic each round, with bonus relics at rounds 5 and 10. Pick Quick for one or two relics.",
        "※ 同紀元優先列無盡。每輪可開遺物，第 5／10 輪另送遺物。只開一兩把可選速刷。",
    ),
    "relic_open.compact_storm": (
        "※ 九重天裂隙有额外奖励。导航台可接下一场，速刷优先地球 / 土星前哨战。",
        "※ Void Storms give a bonus reward. Start the next one from navigation. For quick runs, pick Earth / Saturn Proxima Skirmish.",
        "※ 虛空風暴有額外獎勵。導航台可接下一場，速刷優先選地球／土星前哨戰。",
    ),
    "relic_open.compact_limit": (
        "※ 共 {v1} 场，显示前 {v2} 场。",
        "※ Showing the first {v2} of {v1} fissures.",
        "※ 共 {v1} 場，顯示前 {v2} 場。",
    ),
    "valence.same_weapon": (
        "※ 只可融合两把同款武器。",
        "※ Fusion requires two copies of the same weapon.",
        "※ 只能融合兩把同款武器。",
    ),
    "valence.keep_investment": (
        "※ 保留投入较多的武器。材料的催化剂、Forma、架式 Forma 和透镜不会转移。",
        "※ Keep the more invested weapon. The donor's Catalyst, Forma, Stance Forma and Lens do not transfer.",
        "※ 保留投入較多的武器。材料上的催化劑、Forma、架式 Forma 和專精晶體不會轉移。",
    ),
    "language.tc_install_guide": (
        i18n.TC_INSTALL_GUIDE,
        "Select Traditional Chinese (install language pack) in the admin panel’s language menu.",
        i18n.TC_INSTALL_GUIDE,
    ),
    "admin.platform.pc": ("国际服", "PC", "國際服"),
    "admin.platform.ps": ("国际服", "PlayStation", "國際服"),
    "admin.platform.xb": ("国际服", "Xbox", "國際服"),
    "admin.platform.sw": ("国际服", "Nintendo Switch", "國際服"),
    "wiki.modular_note.kitgun": (
        "说明：组合枪部件的实际数值见组装后的武器。",
        "Note: See the assembled Kitgun for its stats.",
        "說明：組合槍部件的實際數值請見組裝後的武器。",
    ),
    "wiki.modular_note.amp": (
        "说明：增幅器部件的实际数值见组装后的武器。",
        "Note: See the assembled Amp for its stats.",
        "說明：增幅器部件的實際數值請見組裝後的武器。",
    ),
    "construction.unnamed_project": ("项目 {number}", "Project {number}", "項目 {number}"),
    "construction.unnamed_event": ("事件未识别", "Event unidentified", "事件未識別"),
    "construction.unnamed_source": (
        "※ DE ProjectPct 仅提供该槽位的进度",
        "※ DE ProjectPct provides only the progress for this slot",
        "※ DE ProjectPct 僅提供該欄位的進度",
    ),
    "engine.local_runtime_missing": (
        "独立引擎未运行或无法连接",
        "The local standalone engine is not installed, and no running simulation service was reached",
        "獨立引擎未運行或無法連線",
    ),
    "engine.request.timeout": (
        "完整模拟服务无法连接或响应无效",
        "Simulation service request timed out",
        "完整模擬服務無法連接或響應無效",
    ),
    "engine.install.prerequisites": (
        "自动部署需要在插件主机准备 Git、Bash 和 Rust 1.97 或更新版本",
        "Automatic installation requires Git, Bash, and Rust 1.97 or later on the plugin host",
        "自動部署需要在外掛主機準備 Git、Bash 與 Rust 1.97 或更新版本",
    ),
    "engine.install.portable_failed": (
        "完整模拟引擎安装未完成（{detail}）",
        "Full simulation engine installation failed ({detail})",
        "完整模擬引擎安裝未完成（{detail}）",
    ),
    "engine.install.portable_failed_summary": (
        "完整模拟引擎安装未完成",
        "Full simulation engine installation failed",
        "完整模擬引擎安裝未完成",
    ),
    "engine.install.download": ("下载引擎源码", "Downloading engine source", "下載引擎原始碼"),
    "engine.install.build": ("编译引擎", "Building the engine", "編譯引擎"),
    "engine.install.verify": ("验证引擎版本", "Verifying the engine version", "驗證引擎版本"),
    "engine.install.start": ("启动本机引擎", "Starting the local engine", "啟動本機引擎"),
    "engine.install.phase_failed_detail": (
        "{phase}失败（{detail}）",
        "{phase} failed ({detail})",
        "{phase}失敗（{detail}）",
    ),
    "engine.install.phase_failed": ("{phase}失败", "{phase} failed", "{phase}失敗"),
    "scan.panel_conflict.field": (
        "面板{field}同指标读数存在冲突",
        "Conflicting panel values for {field}",
        "同一面板屬性「{field}」的讀值不一致",
    ),
    "scan.card_lines.scan_mods.one": (
        "◆ 识别：{n_mods} 张卡{cap}{verdict}",
        "◆ Scan: {n_mods} mod{cap}{verdict}",
        "◆ 辨識：{n_mods} 張卡{cap}{verdict}",
    ),
    "lich.auctions.one": (
        "{weapon} 玄骸拍卖（{count}条{filters}）",
        "{weapon} Lich Weapon Auctions ({count} listing{filters})",
        "{weapon} 武器拍賣（{count} 筆{filters}）",
    ),
    "help.row.rank": (
        "排行 [类别]　WM 成交价排行",
        "rank [category]　WM price rankings",
        "排行 [類別]　WM 成交價排行：戰甲／MOD／賦能／遺物等",
    ),
    "help.row.natahgasa_shop": (
        "娜塔喀萨 / 言录使　Tau 周商店｜苦栓周常（加 刷新 立即重抓）",
        "natahgasa / acrichis　Tau weekly shop | Acrithis wares (+ refresh)",
        "娜塔咖薩 / 渡域商店　Tau 週商店｜渡域每週貨單（加 刷新 立即重抓）",
    ),
    "help.row.drops_wfplan": (
        "掉落 词 / MOD 词 / 远征 物品　双向掉落表｜MOD 检索｜遗物路线概率规划",
        "drops / mod / wfplan　Drop lookup | Mod search | Relic route planner",
        "掉落 詞 / MOD 詞 / 遠征 物品　雙向掉落表｜MOD 檢索｜遺物路線機率規劃",
    ),
    "help.row.player_daily": (
        "今日 / 清单 / 缺件 / 精通　今日轮换｜日常周常打卡｜Prime 缺件｜装备精通",
        "today / checklist / foundry / mastery　Daily digest | Checklist | Foundry | Mastery",
        "今日 / 清單 / 缺件 / 精通　今日輪換｜日常週常打卡｜Prime 缺件｜裝備精通",
    ),
    "timers.name_coda": ("终幕武器", "Coda Weapons", "勾瘩體武器"),
    "timers.name_baro": ("虚空商人", "Void Trader", "虛空商人"),
    "steel_shop.teacher_track": ("《{name}》曲目", "{name}", "《{name}》曲目"),
    "valence.steps.one": (
        "｜到满值还需 {v1} 次融合（用同数值材料）",
        "｜{v1} more fusion to the cap (using materials of equal value)",
        "｜距離上限還需融合 {v1} 次（使用相同數值的素材）",
    ),
    "valence.total_steps.one": (
        "◆ 共需：{v1} 次融合（用同数值材料；材料数值越高可少几次）",
        "◆ Total needed: {v1} fusion (using material of equal value)",
        "◆ 共需融合 {v1} 次（使用相同數值的素材；數值較高的素材可減少次數）",
    ),
}
_FIELD = re.compile(r"[a-z][a-z_0-9]*")


def fields(template: str) -> frozenset[str]:
    if not isinstance(template, str) or not template.strip():
        raise ValueError("template")
    names = set()
    for _, name, format_spec, conversion in Formatter().parse(template):
        if name is None:
            continue
        if not _FIELD.fullmatch(name) or format_spec or conversion:
            raise ValueError(name)
        names.add(name)
    return frozenset(names)


_TC_HELP_ROWS = {
    "most_used": (
        "timers",
        "fissures",
        "bounty",
        "wm",
        "damage",
        "analysis",
        "ranges",
        "riventraits",
        "splice",
    ),
    "daily": ("cetus", "sortie", "arbitration", "alerts", "nightwave"),
    "weekly": (
        "archimedea",
        "descendia",
        "incursions",
        "rotations",
        "natahgasa_shop",
        "construction",
    ),
    "shops": ("voidtrader", "dailydeals", "weekly_shops", "primevault"),
    "market": ("trend", "rank", "wr", "unrolled", "disposition"),
    "relics": ("relic", "parts", "farm", "drops_wfplan", "ducats"),
    "damage": ("scan", "scandamage", "loadoutrecommend", "valence"),
    "info": ("news", "player_daily", "wiki", "subscribe", "subscribe_help"),
}
_TC_BUILTIN_HELP_ROWS = frozenset({"natahgasa_shop", "drops_wfplan", "player_daily"})
_TC_HELP_NOTE_IDS = {
    "damage": ("damage_modifiers", "damage_modes"),
    "info": ("status", "admin", "policy", "digest", "hours", "platform", "cancel"),
}
ADMIN_WORDS = (
    "platform",
    "enable",
    "disable",
    "status",
    "disablecmd",
    "enablecmd",
    "disabled",
    "alias",
    "digest",
)
ADMIN_ALIAS_OPERATIONS = ("add", "remove", "list")
TC_ADMIN_WORDS = ADMIN_WORDS

_TC_ONLY_MESSAGES = {
    *("help.topic." + topic for topic in _TC_HELP_ROWS),
    *(
        "help.row." + row
        for rows in _TC_HELP_ROWS.values()
        for row in rows
        if row not in _TC_BUILTIN_HELP_ROWS
    ),
    *("help.note." + note for notes in _TC_HELP_NOTE_IDS.values() for note in notes),
    *("admin.tc_word." + word for word in ADMIN_WORDS),
}

if _MESSAGES.keys() & _BUILTIN_MESSAGES.keys():
    raise ValueError("duplicate built-in message IDs")
_FIELDS = {key: fields(zh) for key, (zh, en) in _MESSAGES.items()}
_FIELDS.update(dict.fromkeys(_TC_ONLY_MESSAGES, frozenset()))
_PACK_REQUIRED_FIELDS = frozenset(_FIELDS) - {"help.row.rank"}
_FIELDS.update({key: fields(zh) for key, (zh, _, _) in _BUILTIN_MESSAGES.items()})
_FIELDS.update(
    ("admin.word." + word, frozenset()) for word in (*ADMIN_WORDS, *ADMIN_ALIAS_OPERATIONS)
)
if any(fields(en) != _FIELDS[key] for key, (_, en) in _MESSAGES.items()) or any(
    fields(en) != _FIELDS[key] or fields(tc) != _FIELDS[key]
    for key, (_, en, tc) in _BUILTIN_MESSAGES.items()
):
    raise ValueError("built-in template fields")


def validate_messages(messages, *, protocol=2, spec=None, legacy_tc=False):
    legacy_layout = spec is None or spec.formatting.layout == "traditional-chinese"
    required = _PACK_REQUIRED_FIELDS
    if legacy_tc:
        # 已发行的首版繁中包早于双列帮助和新版轮换说明。
        required = required - _TC_ONLY_MESSAGES - {"cycles.cambion_night"}
    if protocol == 3 and not legacy_layout:
        required = (
            required
            - _TC_ONLY_MESSAGES
            - {
                "help.tc_note",
                "font.tc_missing",
                "font.tc_invalid",
                "font.tc_coverage",
            }
        )
    for key, value in messages.items():
        expected = (
            frozenset({"vendor"}) if legacy_tc and key == "coda.vendor_note" else _FIELDS.get(key)
        )
        if expected is None or fields(value) != expected:
            raise ValueError(key)
        if key.startswith("help.row.") and (
            value.count("　") != 1 or not all(part.strip() for part in value.split("　"))
        ):
            raise ValueError(key)
    return MappingProxyType(messages), frozenset(required - messages.keys())


def ui(message_id: str, locale=None, **args) -> str:
    expected = _FIELDS[message_id]
    if args.keys() != expected:
        raise ValueError((message_id, expected, args.keys()))
    spec = i18n.locale_spec(locale)
    view = i18n.locale_view(spec.id)
    while view:
        if message_id in view.messages:
            return view.messages[message_id].format_map(args)
        view = i18n.registry().views.get(view.spec.ui_fallback)
    if message_id in _BUILTIN_MESSAGES:
        zh, en, tc = _BUILTIN_MESSAGES[message_id]
        return (
            zh if spec.id == "zh" else tc if spec.formatting.layout == "traditional-chinese" else en
        ).format_map(args)
    return _MESSAGES[message_id][spec.id != "zh"].format_map(args)


def push_notice(reason: str) -> str:
    """只允许投递策略返回的原因键，发布时逐项核对三语文案。"""
    if reason == "push.profile_unavailable":
        return ui("push.profile_unavailable")
    if reason == "push.qq_waiting":
        return ui("push.qq_waiting")
    if reason == "push.replies_only":
        return ui("push.replies_only")
    if reason == "push.disabled":
        return ui("push.disabled")
    if reason == "push.reload":
        return ui("push.reload")
    if reason == "subscription.push_disabled":
        return ui("subscription.push_disabled")
    if reason == "digest.enable_push_first":
        return ui("digest.enable_push_first")
    raise ValueError("Unknown notification policy")


def tc_help_topics():
    """读取繁中帮助卡的分组、两列指令行和注脚。"""
    titles = {topic: ui(f"help.topic.{topic}") for topic in _TC_HELP_ROWS}

    def _row_pair(row: str) -> tuple[str, str]:
        left, right = ui(f"help.row.{row}").split("　", 1)
        if row == "weekly_shops" and "娜塔咖薩" not in left and "娜塔喀萨" not in left:
            left = left + " / 娜塔咖薩"
        return left, right

    topics = {
        titles[topic]: [_row_pair(row) for row in rows] for topic, rows in _TC_HELP_ROWS.items()
    }
    notes = {
        "": [ui("help.tc_note")],
        titles["damage"]: [
            ui(key).removeprefix("· ").replace("　", "：", 1)
            for key in (
                "damage.help.target_default",
                "damage.help.target_ranking",
                "damage.help.target_overrides",
            )
        ],
    }
    for topic, keys in _TC_HELP_NOTE_IDS.items():
        notes.setdefault(titles[topic], []).extend(
            ui("damage.help.engine_equipment")
            if key == "damage_modifiers"
            else ui("help.note." + key)
            for key in keys
        )
    return topics, notes


def localized_help_topics():
    if i18n.uses_tc_pack() and "help.topic.most_used" in i18n.locale_view().messages:
        return tc_help_topics()
    from .parser import COMMAND_GROUPS

    commands = i18n.localized_commands()
    topics = {}
    for group in COMMAND_GROUPS:
        rows = [
            (" / ".join(row.aliases), row.summary)
            for row in commands.values()
            if row.group == group
        ]
        if rows:
            topics[ui("help.group." + group)] = rows
    return topics, {}
