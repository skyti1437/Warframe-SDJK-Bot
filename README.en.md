# AstrBot Plugin · Warframe SDJKBOT (`astrbot_plugin_warframe_sdjkbot`)

[简体中文](https://github.com/skyti1437/Warframe-SDJK-Bot/blob/main/README.md) | **English** | [Changelog](https://github.com/skyti1437/Warframe-SDJK-Bot/blob/main/CHANGELOG.en.md) | [Report an Issue](https://github.com/skyti1437/Warframe-SDJK-Bot/issues)

Look up Warframe from your group chat on QQ, Telegram, Discord, Slack, KOOK and other platforms supported by AstrBot: **world state, market prices, relics and parts, damage calculation, build screenshot reading, riven analysis, Kuva / Tenet / Coda weapon auctions, Baro Ki'Teer predictions and event subscriptions**. Replies are rendered as Orokin-style image cards, and the plugin ships with an admin panel inside the AstrBot dashboard.

Replies can be in **Simplified Chinese, English, or Traditional Chinese** (international servers only; Traditional Chinese is available via optional official language and font packs in the admin panel). English and Traditional Chinese modes use DE's official names for nodes, missions, items, weapons and factions wherever available.

Commands take **free-form arguments**. Enter `command + content + modifiers` in any order, separated by spaces. The plugin provides **59 main commands**. Send `wfhelp` to see the commands enabled in your chat.

> Found a bug, translation or calculation discrepancy, card layout glitch, or have a feature request? Please open an issue on [GitHub Issues](https://github.com/skyti1437/Warframe-SDJK-Bot/issues) (including the command you sent, screenshots, or error logs helps a lot).

Version history: [CHANGELOG.en.md](https://github.com/skyti1437/Warframe-SDJK-Bot/blob/main/CHANGELOG.en.md) ([简体中文](https://github.com/skyti1437/Warframe-SDJK-Bot/blob/main/CHANGELOG.md)).

---

## Card gallery

| Current Arbitration | Relic rewards |
| :---: | :---: |
| ![Current and upcoming Arbitration](assets/readme/en-arbitration.png) | ![Meso A1 relic rewards and availability](assets/readme/en-relic.png) |
| **Steel Path Void Fissures** | **Riven stat ranges** |
| ![Steel Path Void Fissures grouped by era](assets/readme/en-fissures.png) | ![Rubico Prime Riven stat ranges](assets/readme/en-riven-ranges.png) |
| **Legacy damage card (historical example)** | **Command list** |
| ![Legacy Soma damage estimate card](assets/readme/en-damage.png) | ![English command list](assets/readme/en-help.png) |

> The examples use saved game data. The Arbitration card uses UTC+08:00. See [Configuration](#configuration) to choose your display time zone.

## Install

1. Have AstrBot (4.x) and a platform adapter running (NapCat / aiocqhttp, QQ official bot, Telegram, Discord, Slack, KOOK, …).
2. Search for **Warframe SDJKBOT** in the AstrBot plugin market and install it. Or place this repository in `data/plugins/astrbot_plugin_warframe_sdjkbot/` and run `pip install -r requirements.txt` (only `httpx` and `pillow`).
3. Reload the plugin and send `wfhelp`.

Image cards use a bundled SC Regular face covering 3,500 common Han characters and card vocabulary. Appearance can install the enhanced SC Regular and Bold pack (about 33.4 MB). User fonts live in the plugin data directory and survive updates. Wiki queries show structured cards from bundled data. The full Wiki introduction pack (about 5.58 MB) adds bilingual articles where available. Clickable links are sent separately.

The 11-page admin panel needs AstrBot ≥ 4.24.1 and is visible only to dashboard admins (including **Command switches** and **Damage engine**). Choose Simplified Chinese or English on first setup. You can later set the interface language separately from the default card language. Appearance previews use the saved card language. Open **Command statistics** for 7-day and 30-day counts, outcomes and approximate handler latency.

### Set up the damage engine

New installations start with `damage`, `build`, `traits`, `scan`, and `scandamage` off. To enable commands that need the engine, open **Damage Engine**, save an unused local port such as `8765`, and select **Download and deploy**. The installer supports Rust runtimes for Linux x86_64, Linux arm64, macOS arm64, and Windows x86_64.

If you already run a compatible service, enter a custom HTTP(S) address that AstrBot can reach and a Bearer token if required. Save and select **Check saved service**. A valid custom address is used for simulations and connection checks. When the engine is ready, enable the commands you need in **Command Switches**. You can enable experimental `scan` independently with a vision provider to read and check builds.

## Quick start

To get English replies, either add `-en` to a message, or have a group admin run `.language en` once for the chat, or set `default_language` to `en` in the plugin settings (see [Display language](#display-language)).

| Send | You get |
| --- | --- |
| `wfhelp` | The enabled commands |
| `fissures` · `fissures steel survival` | Void Fissures; filter by Steel Path, mission type or era |
| `arbitration` · `arbitration efficient` | Current and upcoming Arbitrations with community ratings |
| `baro` | Baro Ki'Teer's location and stock |
| `relic Axi A2` · `parts Rubico Prime Barrel` | Relic rewards / where a part drops |
| `wm soma prime set` | warframe.market sell orders |
| `wr glaxion Critical Chance` | Riven auctions for a weapon |
| `damage Soma vs Heavy Gunner 100 Serration` | After setup, the selected build's stats and average DPS over the simulation window |
| `subscribe fissure steel axi survival` | A push alert when a matching fissure appears |
| `裂隙 -en` | Any Chinese command, answered in English |

English filter words for `fissures` (`steel`, `survival`, `axi` …) are recognized when the reply is in English; in a Chinese chat use `fissures steel survival -en` or the Chinese words. English words for `arbitration`, `wm` / `wr` and `subscribe` work in either language.

## Common commands

English command words are matched only as **the first word** of a message (so `what is the news` is not a command). Chinese commands keep their usual behaviour. Each line lists the English words; the Chinese word works too.

| Group | English commands | What it does |
| --- | --- | --- |
| Cycles and daily | `timers` `cetus` / `cycle` / `cycles` `bounty` / `bounties` `fissure` / `fissures` `sortie` `archon` / `archonhunt` | Open-world cycles, bounties and rewards, fissure list |
| Missions and rotations | `arbi` / `arbitration` `arbtable` `eda` / `deeparchimedea` `eta` / `temporalarchimedea` `descendia` `incursions` `vstorm` / `voidstorms` | Arbitration, Deep and Temporal Archimedea, weekly rotations |
| Shops | `baro` / `voidtrader` `darvo` / `deals` `acrithis` `sp` / `steelpath` `slivers` / `palladino` `varzia` `primevault` `clanwk` / `clanrewards` `wfsales` / `flashsales` | Trader stock and arrival, Steel Essence shop, Prime Resurgence exchange and vaulted items, weekly offers |
| Relics and parts | `relic` / `relics` `parts` `farm` `relicrun` / `openrelic` `ducats` | Rewards, sources and availability, full Prime set farming plans, Ducat rankings |
| Market and rivens | `wm` `wr` `rm` `trend` `rank` / `ranking` `rgrade` / `rivenanalysis` `rrange` / `rivenranges` `splice` `dispo` / `disposition` | warframe.market orders and auctions, price trends, riven stat ranges and grading |
| Weapon auctions | `xh <weapon> [element] [min %] [ephemera]` | Kuva, Tenet and Coda weapons. Try `xh Tenet Arca Plasmor radiation 50`. |
| Damage and builds | `damage` / `dmg` `scan` `scandmg` / `scandamage` `build` `traits` `valence` | Simulate damage, read and check build screenshots, search builds with or without a Riven, and compare Riven stats |
| Info | `news` `alerts` `invasions` `events` `nw` / `nightwave` `calendar` `simaris` / `synthesis` `kuva` `incarnon` `tenet` `coda` `conclave` `wfleet` / `construction` `wiki <term>` `translate <term>` | News, limited-time content, weekly weapons, wiki links and bilingual names |
| Subscriptions | `subscribe` / `sub` | Push alerts (see [Subscriptions](#subscriptions)) |
| Help and status | `wfhelp` `wfstatus` | Full command list and chat status (status requires admin permission) |

`wm` / `wr` accept English modifiers such as `buy`, `max`, `radiant`, `offline`, `madurai` and `neg` (negative riven stat), and English item and part names. Stats can be written in full, abbreviated or run together; `wr glaxion Critical Chance` and `wr glaxion CC` are the same query.

Modifiers work with any command: `-2` / `-3` next page, `-w` plain text, `-t` force an image, `-r` copyable in-game whisper text (market listings), `-pc` / `-ps` / `-xb` / `-sw` platform (all four now share data and show as International).

Send `eda`, `eta`, `sp`, `nw` and `simaris` as standalone commands. They also accept modifiers such as `-en` and `-w`. The existing menu names still work.

Group admin commands start with a dot. Use `.platform`, `.enable push` / `.disable push`, `.status`, `.language`, `.menu`, `.disablecmd` / `.enablecmd`, `.disabled`, `.alias` or `.digest`. The Chinese forms (`.默认平台`, `.开启 推送`, `.语言`, `.菜单` …) also work. Once group push is enabled, send `.digest on 08:00` to schedule a daily digest or `.digest off` to stop it.

## Display language

The reply language is chosen in this order:

1. **Per message**: `-en` or `-cn` at the end of a message (for example `fissures -cn`, `裂隙 -en`).
2. **Per chat**: set by `.language en` / `.language cn`; `.language default` goes back to the global setting. `.language` alone shows the current language. The Chinese forms are `.语言 en` / `.语言 cn` / `.语言 默认`.
3. **Global**: `default_language` in the plugin settings (`cn` by default, or `en`).

Setting the chat language requires a group admin/owner, an AstrBot admin, or a user listed in `super_admins`. This also applies in private chats; anyone can use `-en` / `-cn` on a single message.

The language you type in and the reply language are independent: English command words do not switch the reply to English, and Chinese commands are answered in English when the chat is set to English.

## Game data translations

Wiki cards use verified English descriptions, abilities, mod effects, recipe ingredients and drop locations where available. Some wiki notes and older recipes can still appear in Chinese. News without a translated title uses the text supplied by the source.

## Subscriptions

`subscribe <event> [filters] [duration]` (Chinese: `蹲`). A group admin must first run `.enable push` in that group.

```text
subscribe fissure steel axi survival     # Steel Path Axi Survival fissures, one alert
subscribe baro forever                    # every Baro Ki'Teer visit
subscribe fissures fri 22-8 forever      # Friday 22:00 to Saturday 08:00 in the display time zone
subscribe help                            # events and filter syntax
subscribe cancel                          # cancel your own subscriptions (admins: the whole group)
```

- Events include `fissure`, `arbitration` / `arbi`, `baro`, `alert`, `invasion`, `incursion`, `darvo`, `nightwave`, `bounty`, `varzia`, `cetus`, `orbvallis`, `deimos` and more; `subscribe help` lists them.
- Fissure filters: words separated by spaces must all match (`steel axi` = Steel Path Axi fissures), and commas mean "any of" (`steel,axi`). Era words (`lith` … `omnia`, or `T1`–`T6`) imply a fissure subscription.
- Without a duration a subscription fires once; add `forever`, or a number of hits / a time window as described by `subscribe help`.
- Enter subscription hours and weekdays in `display_timezone`. `0-24` means all day. The end hour is excluded. Existing subscriptions keep the weekdays and hours you entered. After upgrading, those values follow the display time zone, so their actual notification times shift if that zone differs from Beijing time. Changes to the display time zone take effect on the next push cycle. Game resets follow the source clock. Absolute deadlines are converted for display. Group digests are scheduled using `digest_timezone`.
- **Each subscription remembers the display language it was created in**, and its alerts are sent in that language. Subscriptions created before v1.3.1 have no language field and are treated as Chinese.

## Platforms

Buttons and menus depend on what each platform and AstrBot adapter supports.

- **Command menus**: when AstrBot supports command registration, the plugin registers 20 English commands (`/fissure`, `/sortie`, `/baro`, `/arbi`, `/wm`, `/wr`, `/relic`, `/damage`, `/subscribe`, `/wiki`, `/wfhelp`, …) and AstrBot syncs them to the **Telegram** command menu and **Discord** slash commands. Each command is answered once. For the **QQ official bot**, send `.menu` (`.菜单`) to get a list to enter by hand in the QQ open platform console (Advanced settings, type "command"); tapping an entry fills it into the input box, and in groups the bot must be mentioned.
- **QQ official bot**: buttons and "image + buttons in one message" are Markdown messages; old QQ clients without Markdown support may not show them. Turn off `qq_merge_image_actions` (send images separately) and `qq_markdown_cards` (plain-text cards) if needed. Buttons and Markdown are enabled only for the `qq_official` (WebSocket) adapter; `qq_official_webhook` gets text and images. In groups, buttons fill the input box for the user to send; in private chats, action buttons send directly.
- **Telegram**: to send plain-word commands (Chinese or English) in a group, turn off privacy mode with BotFather `/setprivacy`, or make the bot a group admin. With privacy mode on, the bot only receives some messages, such as commands explicitly addressed to it (`/fissure@your_bot`); see the [Telegram bot FAQ](https://core.telegram.org/bots/faq#what-messages-will-my-bot-get). Buttons can run actions, and copy natively when the SDK supports it.
- **Discord**: the AstrBot Discord adapter requests the Message Content and Server Members privileged intents; enable both on the Bot page of the Discord developer portal, or the gateway refuses the connection. The 20 menu commands appear as slash commands; other commands are sent as messages with AstrBot's wake prefix.
- **Slack**: text cards by default (image upload in the AstrBot Slack adapter is not yet reliable: a failed upload drops the whole message); add `-t` to force an image, which needs the `files:write` scope. Buttons need Socket mode (Webhook mode is text only). The app needs at least `chat:write`, and the Socket mode app-level token needs `connections:write`. Slack treats messages starting with `/` as slash commands, so in channels use "@bot command"; in private messages send the command directly.
- **KOOK**: action buttons are supported.
- **Lark / Feishu and other platforms without button callbacks**: text and image output. NapCat keeps plain commands and the `-r` whisper text.
- In-game whisper buttons only copy text for pasting into the game.

The first `scan` card shows the recognized build and checks it against the screenshot. When `scandamage` is enabled and the engine is ready, `scan_detail_mode=auto` uses buttons for on-demand simulation where supported and otherwise attempts to include the result with the reply. `lazy` always waits for a request. `eager` simulates the confirmed build with the reply. Each scan record belongs to the chat and the original sender and expires after 30 minutes.

## Screenshot reading (optional)

`scan` (build screenshots) and riven screenshots need a vision model channel that you add in AstrBot; the plugin itself has no built-in model and holds no API keys. Riven and build reading can use separate channels (`vision_provider_id_riven`, `vision_provider_id_scan`, …); an explicitly selected channel is used alone and the read stops if it is unavailable.

Rivens can be read in three ways: **local OCR** (on the plugin machine, off by default, engine and models downloaded or provided by the admin), **single model** (`riven_single_ocr`) or **dual model** (main read plus a line-by-line stat read). English client screenshots are supported: local OCR detects Chinese or English card text, and vision models use English prompts in English chats. Only fully accepted reads are priced; the plugin checks the result, but a model returning text does not guarantee every value was read correctly. Details and trade-offs are in the Chinese page sections on vision models and local OCR.

## Configuration

Edit settings on the plugin config page in AstrBot, or on the admin panel **Settings** page. Common ones:

| Key | Meaning |
| --- | --- |
| `default_language` | Display language when the chat has none: `cn` (default) / `en` |
| `display_timezone` | Time zone for replies, cards, notifications, the admin panel and subscription windows. Defaults to the AstrBot runtime's system time zone. Fixed offsets such as `UTC+10:00` and `UTC+05:30` are available. |
| `worldsource` | World state source: `de` = DE official (default, supports multi-mirror failover via `de_worldstate_urls`) / `warframestat` = community mirror |
| `wiki_link_source` | Wiki links use the official English Warframe Wiki by default. Chinese replies can use Huiji Wiki. Add `huiji` at the end of a Chinese-mode query to use it once. |
| `damage_engine_portable_port` | Local engine port. Save an unused port before downloading and deploying. |
| `damage_engine_url` / `damage_engine_token` | Custom remote engine address and optional Bearer token. A valid custom address is used for calculations and connection checks. |
| `digest_timezone` | Time zone for the daily group digest. Defaults to `Asia/Shanghai`. |
| `default_platform` | `pc` / `ps` / `xb` / `sw` (groups can override with `.platform`) |
| `render_mode` | `image` (default) / `auto` (images for long replies only) / `text` |
| `super_admins` | Sender IDs allowed to use admin commands anywhere |
| `scan_detail_mode` | `auto`, `lazy`, or `eager` for calculations from a build scan. Requires `scandamage` and a ready engine. |
| `flaresolverr_enabled` / `flaresolverr_urls` | Optional FlareSolverr fallback for wiki-based data |
| `community_data_url` | Community data URL; empty uses the `bot-data` branch of this repository |
| `push_interval` / `proxy` / `http_timeout` | Push polling interval and network settings |

**Keeping data fresh**: live data (world state, market, Arbitration schedule) is queried directly. Tenet / Coda valence values and the weekly Acrithis offers are fetched in the background on first start; the plugin first tries the wiki over plain HTTP, then FlareSolverr if enabled, then the community snapshot on the [`bot-data` branch](https://github.com/skyti1437/Warframe-SDJK-Bot/tree/bot-data). Cards say when a value has not been fetched yet. When the plugin runs in a container, point `flaresolverr_urls` at the container name (for example `http://flaresolverr:8191`) or the Docker gateway; `127.0.0.1` usually does not reach the host.

**Market quota**: every warframe.market request made by the plugin shares one budget: under 3 requests per second and at most 3 at a time for normal endpoints; auction search is stricter. Busy requests wait up to about 15 seconds and then report "busy" (which does not mean there are no listings); 429 / `Retry-After` pauses requests. This is the plugin's own conservative pacing based on the [warframe.market API rules](https://docs.warframe.market/docs/rules/overview/), not an official guarantee; the plugin is not an official or endorsed client.

## Data sources

| Data | Source | Notes |
| --- | --- | --- |
| World state | DE official `api.warframe.com` | Live |
| Drop tables | [WFCD/warframe-drop-data](https://github.com/WFCD/warframe-drop-data) + DE official drop page | MIT |
| Items / weapon base stats | [WFCD/warframe-items](https://github.com/WFCD/warframe-items) (MIT) + DE Public Export | Originally from DE |
| Mod ranks and values | DE Public Export (`ExportUpgrades`) | Originally from DE |
| Weapon attacks, Incarnon forms, CO classes, Archgun stats | [wiki.warframe.com](https://wiki.warframe.com) weapon data modules and pages | CC BY-NC-SA 3.0 |
| Mod interactions | English wiki `Module:Mods/data` + DE Public Export + [warframe-public-export-plus](https://github.com/calamity-inc/warframe-public-export-plus) | CC BY-NC-SA 3.0 / MIT |
| Enemy stats | English wiki `Module:Enemies/data` + warframe-public-export-plus | CC BY-NC-SA 3.0 / MIT |
| English and Chinese names | DE Public Export (via warframe-public-export-plus) | Originally from DE |
| Riven stat pools | DE Public Export + warframe-public-export-plus + the project's own warframe.market listing samples | MIT / originally from DE |
| Market / auctions | warframe.market | Shared quota, see above |
| Bounty rotations / Steel Path Incursions | [browse.wf](https://browse.wf) | calamity-inc open source project |
| Arbitration schedule and ratings | [arbi.wf.wiki](https://arbi.wf.wiki) | Community site, unofficial |
| Element bonuses, Baro history, wiki card text (excerpted, translated, rearranged), old riven dispositions | [wiki.warframe.com](https://wiki.warframe.com) | [CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/); applies to this data only |
| Font | Noto Sans CJK SC subset (© Adobe) | SIL OFL 1.1, see `core/data/fonts/OFL.txt` |

Damage and build searches use the standalone engine. Compare results using the equipment, target, and simulation duration shown on the card. Earlier damage formulas were cross-checked against [wfsim](https://github.com/magenie33/wfsim) (no code copied). The Baro Ki'Teer prediction is a statistical guess from wiki visit history, **not an official forecast**. The bounty camp ("tent") calculation follows the public algorithm of [calamity-inc/wf.browse.oracle](https://github.com/calamity-inc/wf.browse.oracle), reimplemented in Python without copying its files.

## Privacy

- The plugin runs only on your own bot and reports nothing to third parties; queries go directly to the public data sources above.
- Runtime data (group settings, subscriptions, appearance, render cache) is written to `data/plugin_data/astrbot_plugin_warframe_sdjkbot/` and never enters the repository.
- With model-based reading, screenshots you send are passed to the model provider configured for that task. With local OCR enabled, riven reading stays on the plugin machine and never falls back to a model.
- Images in chat are fetched with size, timeout and redirect limits; QQ headers are sent only to QQ hosts.
- Failed build reads are **not saved** unless `scan_debug_save` is on (at most 3 images in `scan_debug/`).
- Only dashboard admins can open the admin panel; chat and subscriber IDs are masked by default.

## AI notice

The plugin contains no model and holds no API keys. Screenshot reading uses the multimodal models you configure in AstrBot; Q&A-style questions go through AstrBot's own LLM and knowledge base, not this plugin. Most of the code was written with AI assistance: the author (Sky) provided requirements, screenshots and test feedback, and AI wrote code, checked data and wrote tests and documentation.

## License and fan work notice

- **Code**: GPL-3.0 (see `LICENSE`).
- **Wiki-derived data** listed above: CC BY-NC-SA 3.0. Third-party MIT notices for WFCD/warframe-items and calamity-inc/warframe-public-export-plus are reproduced below.
- **Plugin icon**: taken from the official Warframe Fan Kit (`LotusEmblemIcon`), © Digital Extremes, used in this non-commercial fan work; this does not imply affiliation with or endorsement by DE.
- **Unofficial**: Warframe and related trademarks, game icons, names and translations belong to Digital Extremes. This plugin is a fan work and is not affiliated with Digital Extremes.

### Third-party notices (MIT)

- [WFCD/warframe-items](https://github.com/WFCD/warframe-items): Copyright (c) 2017 Kaptard
- [calamity-inc/warframe-public-export-plus](https://github.com/calamity-inc/warframe-public-export-plus) (pinned commit `513105d`): Copyright (c) 2024-2026 Calamity, Inc.; Copyright (c) 2026 AMelonInsideLemon

```text
MIT License

Copyright (c) 2024-2026 Calamity, Inc.
Copyright (c) 2026 AMelonInsideLemon

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

---

## Feedback & Issues

If you run into any bugs, unexpected command behavior, translation or calculation inaccuracies, card rendering issues, or have suggestions while using the plugin, please open an issue on [GitHub Issues](https://github.com/skyti1437/Warframe-SDJK-Bot/issues). Attaching the command used, plugin version, screenshots, or logs makes troubleshooting much faster.

---

Development: clone the full repository with `git clone https://github.com/skyti1437/Warframe-SDJK-Bot.git` (market packages and GitHub "Download ZIP" contain runtime files only). Run `python scripts/run_checks.py` before changing formulas or layouts; see the development section of the Chinese page for details.
