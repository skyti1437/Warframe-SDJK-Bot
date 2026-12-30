"""限时商店、轮换、武器效价与兑换。"""


def messages() -> dict[str, tuple[str, str]]:
    return {
        "baro.title": ("虚空商人", "Void Trader"),
        "baro.inventory": ("在售货单", "Items for Sale"),
        "baro.product": ("商品", "Item"),
        "baro.credits": ("现金", "Credits"),
        "baro.history_source": ("wiki 历史统计", "wiki visit history stats"),
        "baro.forecast_hint": (
            "※ 想看下期可能卖什么：发「奸商 预测」（基于 wiki 的 {value_1} 次到访统计）",
            '※ Want to know what he may sell next time? Send "baro predict" (based on {value_1} visits recorded on the wiki)',
        ),
        "baro.arrived": (
            "◆ 状态：{trader_name} 已抵达 {loc}",
            "◆ Status: {trader_name} has arrived at {loc}",
        ),
        "baro.departs": ("◆ 离开：", "◆ Departs: "),
        "baro.stock_syncing": (
            "◆ 货单：同步中，请稍后再查",
            "◆ Inventory: syncing, please check again later",
        ),
        "baro.stock_count": (
            "◆ 货单：共 {count} 件（{counts}）",
            "◆ Inventory: {count} items ({counts})",
        ),
        "baro.color_legend": (
            "※ 金色＝杜卡德 · 青色＝现金 · 彩色标签＝商品类别",
            "※ Gold = Ducats · Cyan = Credits · Colored tag = item category",
        ),
        "baro.not_arrived": ("◆ 状态：尚未抵达", "◆ Status: Not arrived yet"),
        "baro.arrival_location": ("◆ 抵达地点：{loc}", "◆ Arrival location: {loc}"),
        "baro.arrives": ("◆ 距抵达：", "◆ Arrives: "),
        "resurgence.current": ("本期", "Current"),
        "resurgence.permanent": ("常驻", "Permanent"),
        "resurgence.current_count": (
            "◆ 本期可兑换：{total} 项（第 {page}/{pages} 页）",
            "◆ Current rotation: {total} items (page {page}/{pages})",
        ),
        "resurgence.table": ("◆ 兑换列表", "◆ Redemption List"),
        "resurgence.columns": ("\u3000类别\u3000名称\u3000价格", "\u3000Type\u3000Name\u3000Price"),
        "lich.online_count": (
            "在线合计 {count} 条（共 {value_2} 条）",
            "{count} online ({value_2} total)",
        ),
        "lich.lowest": ("◆ 最低价：", "◆ Lowest price: "),
        "lich.price": ("价格", "Price"),
        "lich.element": ("元素", "Element"),
        "lich.damage": ("伤害", "Damage"),
        "lich.reputation": ("信用", "Rep"),
        "lich.ephemera": ("幻纹", "Ephemera"),
        "lich.listings": (
            "◆ {state}挂单（在线优先 → 伤害降序 → 价格升序）",
            "◆ {state}Listings (online first → damage descending → price ascending)",
        ),
        "lich.legend": (
            "※ 信用 = 卖家交易信誉等级（0~5）；幻纹★ = 带幻纹；游戏在线 → 网页在线 → 离线",
            "※ Rep = seller trade reputation level (0-5); Ephemera★ = has an ephemera; In Game → Web Online → Offline",
        ),
        "baro.category_weapon": ("武器", "Weapons"),
        "baro.category_mod": ("MOD", "Mods"),
        "baro.category_cosmetic": ("外观", "Cosmetics"),
        "baro.category_decoration": ("装饰", "Decor"),
        "baro.category_relic": ("遗物", "Relics"),
        "baro.category_consumable": ("消耗品", "Consumables"),
        "baro.category_bundle": ("礼包", "Bundles"),
        "baro.category_other": ("其他", "Other"),
        "currency.amount": ("{amount}{currency}", "{amount} {currency}"),
        "resurgence.rotation": ("◆ 本期剩余：{remaining}", "◆ Current rotation: {remaining}"),
        "resurgence.next": ("◆ 下一期：{name}｜{when}", "◆ Next rotation: {name}｜opens {when}"),
        "resurgence.next_unannounced": (
            "◆ 下一期：内容 DE 尚未公布｜下一轮 {when}",
            "◆ Next rotation: contents not yet announced by DE｜next round opens {when}",
        ),
        "resurgence.next_unknown": (
            "◆ 下一期：排期 DE 尚未下发（只公布到当前期）",
            "◆ Next rotation: schedule not yet released by DE (only the current rotation is published)",
        ),
        "resurgence.community_source": (
            "※ 社区源只提供本期商品，常驻货单未提供。",
            "※ The community feed only provides the current rotation; permanent stock is unavailable.",
        ),
        "resurgence.count": (
            "◆ 可兑换：本期 {current} + 常驻 {evergreen}，共 {total} 项",
            "◆ Redeemable: {current} current + {evergreen} permanent, {total} total",
        ),
        "resurgence.page_hint": (
            "（第 {page}/{pages} 页，加 -2 / -3 翻页）",
            " (Page {page}/{pages}, add -2 / -3 to flip pages)",
        ),
        "lich.auctions": (
            "{weapon} 玄骸拍卖（{count}条{filters}）",
            "{weapon} Lich Weapon Auctions ({count} listings{filters})",
        ),
        "lich.source": ("warframe.market 玄骸", "warframe.market Lich Weapons"),
        "lich.rep_amount": ("信用{count}", "Rep {count}"),
        "lich.ephemera_present": ("幻纹★", "Ephemera★"),
        "steel_shop.source": (
            "来源 wiki Steel Essence 页（每周轮换 8 件循环）",
            "Source: wiki Steel Essence page (weekly 8-item rotation)",
        ),
        "sliver_shop.source": (
            "来源 wiki.warframe.com/w/Riven_Sliver · 中文名取 DE 官方 language 表",
            "Source: wiki.warframe.com/w/Riven_Sliver · names from the DE official language table",
        ),
        "rotation.snapshot_unavailable": (
            "※ 元素与加成尚未取得，后台自动获取，以游戏内为准",
            "※ Elements and bonuses are not available yet; they are fetched automatically in the background, in-game values prevail",
        ),
        "rotation.snapshot_previous": (
            "（上一轮快照，数值可能已变）",
            " (previous-round snapshot, values may have changed)",
        ),
        "rotation.snapshot_current": ("（本轮快照）", " (this round's snapshot)"),
        "rotation.snapshot_stale": (
            "（数值疑似仍是上一轮：wiki 尚未完整更新，可能已变）",
            " (values look like the previous round: the wiki is not fully updated yet, they may have changed)",
        ),
        "rotation.snapshot_note": (
            "※ 元素与加成为 {v1} 快照{v2}：wiki 武器页玩家上报值（无官方 API，后台自动获取），以游戏内商店为准",
            "※ Elements and bonuses are a {v1} snapshot{v2}: player-reported values from wiki weapon pages (no official API, fetched automatically), the in-game shop prevails",
        ),
        "valence.element_help": (
            "元素写成：电 / 火 / 冰 / 毒 / 冲击 / 磁力 / 辐射，例如「武器融合 电60 火58」",
            'Write elements as electricity / heat / cold / toxin / impact / magnetic / radiation, e.g. "valence electricity60 heat58"',
        ),
        "valence.title": ("效价融合", "Valence Fusion"),
        "valence.bonus": ("加成 {v1}%", "Bonus {v1}%"),
        "valence.steps": (
            "｜到满值还需 {v1} 次融合（用同数值材料）",
            "｜{v1} more fusions to the cap (using materials of equal value)",
        ),
        "valence.result": ("◆ 融合结果：{v1}", "◆ Fusion result: {v1}"),
        "valence.item_note": (
            "※ 必须是同款武器（同一把 Kuva/Tenet/Coda，同系列不同名不行）",
            "※ Both must be the same weapon (the same Kuva/Tenet/Coda weapon; different weapons of one series do not work)",
        ),
        "valence.receiver_note": (
            "※ 只有受体会被保留：材料的催化剂 / Forma / 架式 Forma / 透镜都不转移，务必用投资多的那把当受体",
            "※ Only the receiver is kept: the material's Orokin Catalyst / Forma / Stance Forma / Lens do not transfer, so always use the more invested weapon as the receiver",
        ),
        "valence.cap_note": (
            "※ 满值判定：≥58% 即进位到 60%，所以材料 ≥52.8% 可一步满值",
            "※ Cap rule: ≥58% rounds up to 60%, so a material ≥52.8% reaches the cap in one step",
        ),
        "valence.total_steps": (
            "◆ 共需：{v1} 次融合（用同数值材料；材料数值越高可少几次）",
            "◆ Total needed: {v1} fusions (using materials of equal value; a higher material needs fewer)",
        ),
        "valence.path": ("◆ 融合轨迹（从 {v1}% 到 60%）", "◆ Fusion path (from {v1}% to 60%)"),
        "valence.capped": ("已是满值", "Already at the cap"),
        "valence.instant_cap": (
            "※ 材料 ≥58% 时受体无需再看自身数值，融合后直接 60%",
            "※ With a material ≥58% the receiver's own value no longer matters; the result is 60%",
        ),
        "valence.plan_title": ("效价融合规划", "Valence Fusion Plan"),
        "valence.no_values": ("没有给出可计算的数值", "No values to calculate"),
        "valence.resend": ("按上面的示例重发", "Resend following the examples above"),
        "valence.example_pair": (
            "· 武器融合 电60 火58　两把融合的结果与可选元素",
            "· valence electricity60 heat58　result and element choice for two weapons",
        ),
        "valence.example_steps": (
            "· 武器融合 44　　　　　从 44% 到 60% 需要融合几次",
            "· valence 44　　　　　fusions needed from 44% to 60%",
        ),
        "valence.elements": ("支持元素", "Supported elements"),
        "valence.element_list": (
            "电 / 火 / 冰 / 毒 / 冲击 / 磁力 / 辐射",
            "electricity / heat / cold / toxin / impact / magnetic / radiation",
        ),
        "valence.materials": ("◆ 融合材料：{labels}", "◆ Materials: {labels}"),
        "valence.material_separator": (" + ", " + "),
        "valence.elements_same": (
            "◆ 元素：{elements}（同元素，无需选择）",
            "◆ Element: {elements} (same element, no choice needed)",
        ),
        "valence.elements_choose": (
            "◆ 元素：{elements}（任选其一，不会合成复合元素）",
            "◆ Element: {elements} (pick either; elements never combine into composites)",
        ),
        "valence.element_separator": (" 或 ", " or "),
        "valence.formula": (
            "◆ 公式：结果 = 较高值 {percent}% × 1.1{rounding}",
            "◆ Formula: result = higher value {percent}% × 1.1{rounding}",
        ),
        "valence.rounding": (" → ≥58% 直接进位 60%", " → ≥58% rounds up to 60%"),
        "steel_shop.stock": (
            "◆ 常驻商品：共 {v1} 件，可随时购买",
            "◆ Permanent stock: {v1} items, always available",
        ),
        "steel_shop.items": ("◆ 商品", "◆ Items"),
        "steel_shop.source_note": (
            "※ 精华获取：钢铁之路侵袭 5/个 · Acolyte 2/个 · 夜灵 1/个 · 钢铁裂隙开核桃 1/个 · 清完星球 25",
            "※ Essence sources: Steel Path Incursions 5 each · Acolyte 2 each · Eidolon 1 each · Steel Path fissure Crack Relics 1 each · clearing a planet 25",
        ),
        "steel_shop.total": (
            "※ 轮换按官方锚点推算；各商品精华总价 {v1}（常驻全买 + 轮换各一次）",
            "※ Rotation is estimated from the official anchor; total Essence cost {v1} (all permanent items + each rotation item once)",
        ),
        "steel_shop.title": (
            "钢铁精华兑换 · Teshin 荣誉商店",
            "Steel Essence Shop (Teshin's Honors)",
        ),
        "sliver_shop.stock": (
            "◆ 常驻商品：共 {v1} 件（限购 = 每周可购次数）",
            "◆ Permanent stock: {v1} items (limit = purchases per week)",
        ),
        "sliver_shop.list": ("◆ 兑换列表", "◆ Exchange List"),
        "sliver_shop.columns": ("　商品　价格　每周限购", "　Item　Price　Weekly limit"),
        "sliver_shop.source_note": (
            "※ 碎块获取：开安魂遗物、航道星舰任务、钢铁之路卓越者；每周限购按 wiki 原文（未明示者按一次性解锁）",
            "※ Slivers come from cracking Requiem relics, Railjack missions and Steel Path Eximus; weekly limits follow the wiki (items without a stated limit count as one-time unlocks)",
        ),
        "sliver_shop.title": (
            "裂罅碎块兑换 · 钢铁守望的 Palladino",
            "Riven Sliver Shop (Palladino · Iron Wake)",
        ),
        "acrichis.count": ("◆ 本周货单：{v1} 件", "◆ This week's inventory: {v1} items"),
        "acrichis.inventory": ("◆ 货单", "◆ Inventory"),
        "acrichis.snapshot_note": (
            "※ 每周一 00:00 UTC 轮换（与其它周常同点）；本周货单为社区维护快照，DE 不下发",
            "※ Rotates every Monday 00:00 UTC (same as other weekly resets); this week's inventory is a community-maintained snapshot, not sent by DE",
        ),
        "acrichis.week_title": ("{vendor}本周货单", "{vendor} Weekly Inventory"),
        "steel_shop.item_limit": ("（每周限 {count} 件）", " ({count} per week)"),
        "steel_shop.current": (
            "◆ 本周轮换：{name}（{cost} 精华）｜第 {week}/{weeks} 周 · 每周限购 1 次",
            "◆ This week: {name} ({cost} Essence)｜Week {week}/{weeks} · limit 1 per week",
        ),
        "steel_shop.next": (
            "◆ 下周轮换：{name}（{cost} 精华）",
            "◆ Next week: {name} ({cost} Essence)",
        ),
        "steel_shop.rotation": ("｜距轮换 {remaining}", " ｜ Rotation {remaining}"),
        "steel_shop.group_upgrades": ("Upgrades & Resources", "Upgrades & Resources"),
        "steel_shop.group_armor": ("Armor & Ephemera", "Armor & Ephemera"),
        "steel_shop.group_decor": ("Mods & Decor", "Mods & Decor"),
        "steel_shop.group_glyphs": ("Warframe Action Glyphs", "Warframe Action Glyphs"),
        "steel_shop.group_capture": (
            "The Teacher Photobooth Series",
            "The Teacher Photobooth Series",
        ),
        "steel_shop.item": ("· {name}　{cost} 精华", "· {name}　{cost} Essence"),
        "sliver_shop.reset": (
            "◆ 限购重置：周一 00:00 UTC｜{remaining}",
            "◆ Limits reset: Mon 00:00 UTC ｜ Reset {remaining}",
        ),
        "sliver_shop.item": ("· {name}　{cost} 碎块　{limit}", "· {name}　{cost} Slivers　{limit}"),
        "acrichis.item": ("· {name}　{price} {currency}", "· {name}　{price} {currency}"),
        "acrichis.refresh": ("｜距下次刷新 {remaining}", " ｜ Refresh: {remaining}"),
        "acrichis.columns": ("　商品　价格", "　Item　Price"),
        "rotation.pending": ("待获取", "Pending"),
        "incarnon.stock": ("◆ 本周灵化武器（{v1} 件）", "◆ This week's Incarnon weapons ({v1})"),
        "incarnon.variants": ("（{v1}）", " ({v1})"),
        "incarnon.cadence": (
            "※ 周一 00:00 UTC 换轮（本周期共 {v1} 周，循环往复）；每周可在钢铁回廊 Tier 5 / Tier 10 各选 1 个灵化适配器",
            "※ Rotates Monday 00:00 UTC ({v1}-week cycle, repeating); each week you can pick 1 Incarnon Adapter at Steel Path Circuit Tier 5 / Tier 10",
        ),
        "incarnon.anchor": (
            "来源 Update 43 官方轮换表 · 锚点 Week {v1} 起于 {v2}（周一 UTC）",
            "Source: Update 43 official rotation table · anchor Week {v1} starting {v2} (Monday UTC)",
        ),
        "coda.batch": (
            "◆ 当前批次：⟦q⟧{v1} 批⟦/q⟧｜共 {v2} 批轮换，每 {v3} 天换一次",
            "◆ Current batch: ⟦q⟧{v1}⟦/q⟧｜{v2} batches rotate, every {v3} days",
        ),
        "coda.next_items": ("◆ 下一批 {v1}：", "◆ Next batch {v1}: "),
        "coda.stock": ("◆ 本批武器（{v1} 把）", "◆ This batch's weapons ({v1})"),
        "tenet.stock": (
            "◆ 常驻武器（{v1} 把，随到随买，各 40 个堕落全息密钥）",
            "◆ Permanent weapons ({v1}, buy any time, 40 Corrupted Holokeys each)",
        ),
        "incarnon.title": ("本周钢铁回廊灵化", "Weekly Incarnon Rotation"),
        "tenet.title": ("信条武器轮换", "Ergo Tenet Weapon Rotation"),
        "coda.title": ("终幕武器轮换", "Coda Weapon Rotation"),
        "incarnon.week": (
            "◆ 本周：第 {week}/{weeks} 周｜距换轮 {remaining}",
            "◆ This week: week {week}/{weeks}｜rotation ends: {remaining}",
        ),
        "incarnon.next": ("◆ 下周：", "◆ Next week: "),
        "coda.next_batch": (
            "◆ 距换批：{remaining}（{when}）",
            "◆ Next batch: {remaining} ({when})",
        ),
        "coda.vendor_note": (
            "{vendor} 交替出售两批武器，比 {glast} 的元素加成刷新晚 24 小时。",
            "{vendor} alternates two batches, 24 hours after {glast}'s bonus refresh.",
        ),
        "tenet.refresh": (
            "◆ 距元素加成重生成：{remaining}（{when}，每 {days} 天一次）",
            "◆ Element bonuses regenerate: {remaining} ({when}, every {days} days)",
        ),
        "tenet.vendor_note": ("中继站可用 {currency} 兑换。", "Exchange {currency} at a relay."),
        "resurgence.unlisted": ("{name}（未收录）", "{name} (unlisted)"),
        "rotation.pull_fresh": ("本地已是最新", "Local data is already up to date"),
        "rotation.pull_via_community": (
            "（wiki 抓不到，用的社区快照）",
            " (wiki unreachable, used the community snapshot)",
        ),
        "rotation.pull_via_wfhelper": (
            "（wiki 抓不到，用的 WFHelper）",
            " (wiki unreachable, used WFHelper)",
        ),
        "rotation.pull_updated": (
            "已更新为 wiki 最新数据{via}",
            "Updated to the latest wiki data{via}",
        ),
        "rotation.pull_not_updated": (
            "wiki 还没人更新本轮数据，未覆盖（后台会继续重抓）",
            "The wiki has not been updated for this round yet, nothing overwritten (the background keeps retrying)",
        ),
        "rotation.pull_no_community": (
            "wiki 与社区快照都取不到",
            "Neither the wiki nor the community snapshot is reachable",
        ),
        "rotation.pull_failed": ("重抓失败（详见日志）", "Re-fetch failed (see the log)"),
        "rotation.table_unwired": (
            "该轮换的数据表（core/data/rotations.json -> {key}）尚未接线，请按当前版本校准后填入",
            "The data table for this rotation (core/data/rotations.json -> {key}) is not wired up yet; calibrate it for the current version and fill it in",
        ),
        "rotation.current": ("当前：{items}", "Current: {items}"),
        "rotation.next": ("下一轮：{items}", "Next: {items}"),
        "rotation.pull_rate_limit": (
            "※ 这一小时已重抓 {count} 次（上限 {limit} 次），{minutes} 分钟后可再试；下面是当前数据",
            "※ Already re-fetched {count} times this hour (limit {limit}); try again in {minutes}m. Current data below",
        ),
        "rotation.pull_cooldown": (
            "※ 刚重抓过，{minutes} 分钟后可再试（群管理不受限）；下面是当前数据",
            "※ Just re-fetched; try again in {minutes}m (group admins are exempt). Current data below",
        ),
        "rotation.pull_in_progress": (
            "※ 正在重抓中，请稍后再查；下面是当前数据",
            "※ A re-fetch is in progress, check again shortly. Current data below",
        ),
        "rotation.pull_error": (
            "※ 重抓失败：{error}；下面是当前数据",
            "※ Re-fetch failed: {error}. Current data below",
        ),
        "rotation.pull_done": (
            "※ 已从源头重抓：{status}",
            "※ Re-fetched from the source: {status}",
        ),
        "lich.no_weapon": ("没有写武器名", "No weapon name given"),
        "lich.no_weapon_fix": (
            "按 xh 武器名 [元素] [数值] 的格式重发，例如「xh 赤毒怒雷」",
            'Resend as xh <weapon> [element] [min %], e.g. "xh Kuva Ayanga"',
        ),
        "lich.usage_text": ("xh 武器名 [元素] [数值]", "xh <weapon> [element] [min %]"),
        "lich.examples": (
            "· 示例\u3000xh 赤毒怒雷 ｜ xh 信条弧电离子枪 辐射 ｜ xh 赤毒海克 50",
            "· Examples\u3000xh Kuva Ayanga ｜ xh Tenet Arca Plasmor radiation ｜ xh Kuva Hek 50",
        ),
        "lich.elements_label": ("元素", "Elements"),
        "lich.elements_list": (
            "磁力/电击/毒素/火焰/冰冻/冲击/切割/辐射",
            "magnetic / electricity / toxin / heat / cold / impact / slash / radiation",
        ),
        "lich.known_label": ("已收录", "Known weapons"),
        "lich.known_count": (
            "{count} 个中文写法（赤毒/信条/终幕三类）",
            "{count} name entries (Kuva / Tenet / Coda)",
        ),
        "lich.title": ("玄骸拍卖", "Lich Weapon Auctions"),
        "lich.not_found": ("未找到玄骸武器「{query}」", 'Lich weapon not found: "{query}"'),
        "lich.not_found_fix": (
            "支持赤毒/信条/终幕三类，可只写后半段（如「怒雷」）；或照候选改名重发",
            'Kuva, Tenet and Coda weapons are supported; the second half alone also works (e.g. "Ayanga"), or resend using a suggestion',
        ),
        "lich.query_failed": (
            "warframe.market 查询失败：{error}",
            "warframe.market query failed: {error}",
        ),
        "lich.query_failed_fix": (
            "多为市场限速（429）或网络抖动，稍等一两分钟重试即可",
            "Usually market rate limiting (429) or a network blip; retry in a minute or two",
        ),
        "lich.filter_damage": ("伤害≥{min_dmg}%", "Damage ≥{min_dmg}%"),
        "lich.filter_ephemera": ("带幻纹", "With Ephemera"),
        "lich.no_listings": (
            "◆ 原因：该武器当前没有挂单（冷门武器挂单少，可过段时间再看）",
            "◆ Reason: this weapon has no listings right now (niche weapons have few; check back later)",
        ),
        "lich.no_listings_fix": (
            "※ ⚠ 怎么改：过段时间重发；或换一把同系列武器查",
            "※ ⚠ How to fix: try again later, or check another weapon of the same line",
        ),
        "lich.no_matching_listings": (
            "◆ 原因：暂无符合条件的挂单{filter}",
            "◆ Reason: no listings match{filter}",
        ),
        "lich.no_matching_filter": ("（筛选：{filters}）", " (filter: {filters})"),
        "lich.no_matching_fix": (
            "※ ⚠ 怎么改：去掉元素 / 数值 / 幻纹筛选词，或放宽数值下限后重发",
            "※ ⚠ How to fix: drop the element / value / ephemera filters, or lower the minimum, then resend",
        ),
        "lich.no_category_title": (
            "{name} 玄骸拍卖（市场无此类目）",
            "{name} Lich Weapon Auctions (No Market Category)",
        ),
        "lich.no_category_reason": (
            "◆ 原因：warframe.market 没有「{name}」的拍卖类目",
            '◆ Reason: warframe.market has no auction category for "{name}"',
        ),
        "lich.no_category_note": (
            "◆ 说明：这不是识别失败——中文名已正常匹配到 {slug}，是市场侧没这个类目（已逐把核对全部 {total} 把玄骸武器：{has} 把有挂单、{missing} 把没有）",
            "◆ Note: this is not a recognition failure — the name matched {slug}; the market simply has no such category (all {total} lich weapons checked: {has} have listings, {missing} do not)",
        ),
        "lich.alternatives": ("◆ 替代路径", "◆ Alternatives"),
        "lich.alt_same_line": (
            "· 换一把同系列\u3000发「{example}」",
            '· Try another weapon of the same line\u3000send "{example}"',
        ),
        "lich.alt_site": (
            "· 网站自查\u3000warframe.market/zh-hans/auctions/search?type={kind}&weapon_url_name={slug}",
            "· Check the site\u3000warframe.market/auctions/search?type={kind}&weapon_url_name={slug}",
        ),
        "lich.alt_trade": (
            "· 游戏内交易\u3000这类武器（全部终幕 + 部分近战{sibling}）只能游戏内交易频道收",
            "· In-game trading\u3000these weapons (all Coda + some melee {sibling}) can only be bought in the trade chat",
        ),
        "lich.line_sister": ("信条", "Tenet"),
        "lich.line_lich": ("赤毒", "Kuva"),
        "lich.line_coda": ("终幕", "Coda"),
        "valence.unknown_element": (
            "无法识别的元素：{e1}/{e2}（支持：电击 / 火焰 / 冰冻 / 毒素）",
            "Unrecognised element: {e1}/{e2} (supported: electricity / heat / cold / toxin)",
        ),
        "baro.credits_unknown": ("?现金", "? Credits"),
        "baro.predict_title": ("奸商下期预测", "Void Trader Next Visit Forecast"),
        "baro.predict_title_est": (
            "奸商下期预测（推测）",
            "Void Trader Next Visit Forecast (Estimate)",
        ),
        "baro.predict_unavailable": (
            "预测数据不可用（缺 core/data/baro_history.json）",
            "Forecast data unavailable (core/data/baro_history.json is missing)",
        ),
        "baro.predict_refresh_hint": (
            "刷新方式：scripts/build_baro_history.py（需经 FlareSolverr 抓 wiki）",
            "Refresh with scripts/build_baro_history.py (scrapes the wiki via FlareSolverr)",
        ),
        "baro.predict_next_visit": ("◆ 下次预计到访：{date}", "◆ Next expected visit: {date}"),
        "baro.predict_last": ("上次 {date}", "Last {date}"),
        "baro.predict_sample": ("样本 {visits} 次到访", "Sample: {visits} visits"),
        "baro.predict_history": ("◆ 历史：{summary}", "◆ History: {summary}"),
        "baro.predict_candidates": (
            "◆ 候选库存（按回归度排序，推测）",
            "◆ Candidate Inventory (by return score, estimate)",
        ),
        "baro.predict_ducats": ("{amount} 杜卡德", "{amount} Ducats"),
        "baro.predict_row_meta": (
            "\u3000上次 {last} ｜ 已静默 {silent} 次（均隔 {gap}）｜ 回归度 {score}",
            "\u3000Last {last} ｜ Silent for {silent} visits (avg gap {gap}) ｜ Return score {score}",
        ),
        "baro.predict_disclaimer": (
            "※ 统计推测，不是官方预测（DE 从不公布下期库存）；口径：已静默次数 ÷ 该物品历史平均上架间隔，越接近 1 越可能回归",
            "※ Statistical estimate, not an official forecast (DE never announces the next inventory); score = visits silent ÷ the item's average gap between listings; the closer to 1, the more likely it returns",
        ),
        "baro.predict_missed_tail": (
            "；其后 {missed} 次到访未入库，已按「未上架」计入静默次数",
            "; {missed} later visits are not recorded and count as silent",
        ),
        "baro.predict_snapshot": (
            "※ 历史记录快照：{snapshot}（wiki Module:Baro/data）{tail}",
            "※ History snapshot: {snapshot} (wiki Module:Baro/data){tail}",
        ),
        "steel_shop.missing": (
            "兑换表缺失：core/data/de/steel_shop.json",
            "Shop table missing: core/data/de/steel_shop.json",
        ),
        "sliver_shop.missing": (
            "兑换表缺失：core/data/de/palladino_shop.json",
            "Shop table missing: core/data/de/palladino_shop.json",
        ),
        "acrichis.when_parens": ("（{when}）", " ({when})"),
        "acrichis.pending_suffix": ("（货单待获取）", " (Inventory Pending)"),
        "acrichis.pending_status": (
            "◆ 本周货单待获取，下表仅为候选池",
            "◆ This week's inventory is pending; the table below is only the candidate pool",
        ),
        "acrichis.stale_suffix": ("（货单待更新）", " (Inventory Outdated)"),
        "acrichis.pool_empty": (
            "◆ 商品池：暂无数据（ExportVendors 取不到）",
            "◆ Item pool: no data (ExportVendors unavailable)",
        ),
        "acrichis.stale_check_ingame": (
            "※ ⚠ 本周 5 件货单已过期未更新，请以游戏内言录使商店为准",
            "※ ⚠ This week's 5-item inventory is outdated; check Acrithis in game",
        ),
        "acrichis.vendor_title": ("{vendor}", "{vendor}"),
        "acrichis.pool_title": ("{vendor}商品池", "{vendor} Item Pool"),
        "acrichis.status_stale": (
            "◆ 状态：本周货单已过期未更新，下表仅为候选池",
            "◆ Status: This week's inventory is outdated; the table below is only the candidate pool",
        ),
        "acrichis.status_pool": (
            "◆ 状态：候选池与权重（DE 不下发本周实际货单）",
            "◆ Status: Candidate pool and weights (DE does not send this week's actual inventory)",
        ),
        "acrichis.daily_slots": (
            "◆ 每日槽：另有 {count} 件（船装装饰 / 拍照场景 / 小队增益，每日轮换）",
            "◆ Daily slots: {count} more (ship decor / photo scenes / squad boosts, rotating daily)",
        ),
        "acrichis.weekly_pool": (
            "◆ 周常池（每个槽位每周期出 1 件）",
            "◆ Weekly pool (1 item per slot each cycle)",
        ),
        "acrichis.pool_columns": ("\u3000商品\u3000权重", "\u3000Item\u3000Weight"),
        "acrichis.stale_pool_note": (
            "※ ⚠ 本周 5 件货单已过期未更新，上面只是候选池 —— 本周实际在卖什么请以游戏内言录使商店为准",
            "※ ⚠ This week's 5-item inventory is outdated; the list above is only the candidate pool — check Acrithis in game for what is actually on sale",
        ),
        "acrichis.random_price_note": (
            "※ 价格每周随机变化，DE 不下发本周实际货单；上表是池子与权重，本周实际 5 件以游戏内言录使商店为准",
            "※ Prices are rolled randomly each cycle and DE does not send the actual inventory; the table is the pool and weights; check Acrithis in game for this week's 5 items",
        ),
        "resurgence.unnamed_note": (
            "※ {count} 件官方简中词表未收录，按资产路径显示（标「未收录」）",
            '※ {count} item(s) missing from the official name list, shown by asset path (marked "unlisted")',
        ),
        "resurgence.opens_in": ("{duration} 后开启", "{duration}"),
        "resurgence.title": ("御品阿耶精华", "Prime Resurgence"),
        "resurgence.data_unavailable": ("数据暂不可用", "Data temporarily unavailable"),
        "resurgence.vault_list_title": ("Prime 出库清单", "Prime Vault List"),
        "resurgence.vault_list_current": ("Prime 出库清单（本期）", "Prime Vault List (Current)"),
        "resurgence.group_heading": ("◆ {label}（{count}）", "◆ {label} ({count})"),
        "resurgence.group_warframe": ("Prime 战甲", "Prime Warframes"),
        "resurgence.group_weapon": ("Prime 武器", "Prime Weapons"),
        "resurgence.group_companion": ("Prime 守护 / 同伴", "Prime Companions"),
        "resurgence.vaulted_relics_heading": (
            "◆ 出库遗物（{count}，瓦奇娅处用阿耶精华兑换）",
            "◆ Vaulted Relics ({count}, buy with Aya from Varzia)",
        ),
        "resurgence.relic_parts_unlisted": (
            "· 部件\u3000遗物表未收录（发「遗物 名称」查询）",
            '· Parts\u3000Not in the relic table (send "relic <name>" to look up)',
        ),
        "resurgence.other_more": (" 等 {count} 件", " and {count} items in total"),
        "resurgence.other_note": (
            "※ 另有装饰 / 组合包：{names}{more}（不能用遗物刷取；发「阿耶」看带价格的完整兑换表）",
            '※ Also decor / bundles: {names}{more} (not obtainable from relics; send "varzia" for the full priced list)',
        ),
        "resurgence.vault_empty": (
            "◆ 出库：本期没有出库的 Prime 道具",
            "◆ Vault: no Prime items leaving the vault this rotation",
        ),
        "resurgence.vault_note_relics": (
            "※ 战甲 / 武器 / 守护为整套名；遗物部件取自遗物掉落表快照，单件出处发「遗物 名称」查询",
            '※ Warframes / weapons / companions are full-set names; relic parts come from a drop-table snapshot, send "relic <name>" for a single part',
        ),
        "resurgence.vault_note_sets": (
            "※ 均为整套（不含部件）；部件与出处发「遗物 名称」查询",
            '※ Full sets only (no parts); send "relic <name>" for parts and sources',
        ),
        "lich.status_offline": ("离线", "Offline"),
        "baro.credits_wan": ("{value}万现金", "{value}0k Credits"),
        "baro.credits_exact": ("{value}现金", "{value} Credits"),
    }
