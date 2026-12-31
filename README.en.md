# Warframe SDJKBOT · Orokin v1.6.2

[简体中文](https://github.com/skyti1437/Warframe-SDJK-Bot/blob/main/README.md) · **English** · [Changelog](https://github.com/skyti1437/Warframe-SDJK-Bot/blob/main/CHANGELOG.en.md) · [Report an issue](https://github.com/skyti1437/Warframe-SDJK-Bot/issues) · [Repositories](#editions-and-related-projects) · [Install](#install-or-upgrade)

**A Warframe assistant for AstrBot.** Check live missions, find Prime parts, compare market prices, analyze Rivens and test weapon builds in chat. Track weekly rotations and get alerts for the missions you want.

**Classic** uses Orokin cards and the original dashboard. In WebChat you can filter fissures, set alerts and compare two builds.

Send `wfhelp -en` to see which of the **66 main commands** are enabled in this chat. Add `-en` to any example to request an English reply.

## Chat examples

These are cards rendered by this edition with sample data. Prices, timers, seller names and damage values are illustrative.

| Steel Path fissures · `fissures steel` | Relic rewards · `relic Meso A1` |
| --- | --- |
| ![Missions by era with nodes, factions and time left](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/fissures-en.png) | ![Meso A1 rewards with rarity, Ducats and reference prices](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/relic-en.png) |

## Classic dashboard

In AstrBot, open **Extensions → SDJKBOT** to review command usage and response times. These screenshots use simulated activity.

![Command volume, results and latency in the Orokin dashboard](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/console-en.png)

Use **Command switches** to choose which commands are available. Test colors on a sample before saving your theme.

| Command switches · choose available features | Appearance · preview your colors |
| --- | --- |
| ![Command switches grouped by feature](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/controls-en.png) | ![Editing the Orokin palette and previewing a card in the classic panel](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/appearance-en.png) |

## Editions and related projects

**Enable one edition per AstrBot instance.** Both understand the same commands. To change the look of chat cards while keeping your current panel, install a skin.

| Repository | When to use it |
| --- | --- |
| [Classic · Orokin](https://github.com/skyti1437/Warframe-SDJK-Bot) · [Downloads](https://github.com/skyti1437/Warframe-SDJK-Bot/releases) | Keep the original plugin, subscriptions, Orokin cards, dashboard, fissure filters and build comparison |
| [Void](https://github.com/skyti1437/Warframe-SDJK-Void) · [Downloads](https://github.com/skyti1437/Warframe-SDJK-Void/releases) | Use the Void dashboard and WebChat views to filter offers, test builds, plan relic runs and track progress |
| [Languages, fonts and Wiki content](https://github.com/skyti1437/Warframe-SDJK-Assets) · [Downloads](https://github.com/skyti1437/Warframe-SDJK-Assets/releases) | English and Simplified Chinese come with the plugin. Use the panel to select Traditional Chinese, extra fonts or longer Wiki entries |
| [Card skins and Interface workshop](https://github.com/skyti1437/Warframe-SDJK-Skins) | Get Atlas, Void and Prism skins or learn how to design cards, interactive views and dashboards. Void includes all three skins |
| [Damage engine](https://github.com/skyti1437/warframe-damage-engine) | Both editions can use the same service for damage, build and Riven stat recommendations. Basic queries work without it |

## Try a command

| Task | Send | What you get |
| --- | --- | --- |
| Cycles and missions | `timers`, `fissures steel`, `arbi`, `sortie` | World cycles, fissure eras and factions, Arbitration ratings and time left |
| Weekly rotations and vendors | `incarnon`, `baro`, `steelpath`, `natahgasa` | Rotating weapons, visits, stock and costs |
| Relics and drops | `relic Meso A1`, `parts Wisp Prime Systems Blueprint`, `drops Hammer Shot` | Relic rewards, relics for a specific part and mod drop locations |
| Squad runs | `wfplan Volt Prime 4p 2r 200t`, `ducats gold` | A plan based on your squad, rounds and Void Traces, plus Ducat values |
| Market and auctions | `wm Serration`, `trend Serration`, `wr Rubico`, `xh Kuva Hek` | Sell orders, trade history, Riven and weapon auctions |
| Rivens and builds | `dispo Rubico Prime`, `rivenranges Rubico Prime 3+1-`, `damage Karak`, `build Phenmor` | Disposition, stat ranges, damage and suggested builds |
| Build screenshots | Send `scan` with a screenshot, then `scandamage` | Check mod slots and ranks before calculating damage |
| Personal progress | `checklist`, `foundry Volt Prime`, `mastery Volt Prime`, `today 40m` | Record progress, check missing parts and plan a session |
| Reference | `wiki Serration`, `translate Serration` | Wiki entries and names in English and Chinese |
| Notifications | `subscribe fissures steel survival 1h` | Get an alert when a matching mission appears, where push is enabled |

Damage calculations, builds and Riven stat recommendations require an engine connection. Screenshot reading needs a configured image reader. Your platform and administrator determine which commands and notifications are available.

Mention the bot first if required. In official QQ groups, help buttons fill the composer. Review and send the command to run it.

Use `-w` for text, `-t` for an image and `-2` for page two. The command language and reply language are independent. For example, `裂隙 -en` returns the fissure list in English.

## Market prices and volume

Compare what sellers are asking with the recent median trade price. An offer may change before you contact the seller.

| Sell orders · `wm Serration` | Trade history · `trend Serration` |
| --- | --- |
| ![Serration offers with price, quantity and seller status](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/wm-en.png) | ![Median prices and trade volume for Serration](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/trend-en.png) |

## Missions, Rivens and builds

| World cycles · `timers` | Arbitration · `arbi` |
| --- | --- |
| ![Open-world cycles and daily and weekly timers](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/timers-en.png) | ![Current node, mission type, rating and next Arbitration](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/arbitration-en.png) |

To check a roll, try `rivenanalysis Rubico Prime CriticalChance225 CriticalDamage178 -Zoom36`. To test a build, send `scan` with your screenshot, check the recognized slots and send `scandamage` in the same chat.

| Riven analysis · `rivenanalysis` | Build screenshot and damage · `scan → scandamage` |
| --- | --- |
| ![Rubico Prime critical chance, critical damage and negative zoom rolls within their ranges](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/analysis-en.png) | ![Target settings, Serration rank and average DPS over 30 seconds for a scanned Karak build](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/scandamage-en.png) |

## Planning and weekly shops

| I have 40 minutes | What can I get this week? |
| --- | --- |
| ![Timed mission plan with an ordered list of tasks](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/session-en.png) | ![Natahgasa with quantities and resource costs](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/weekly-en.png) |
| `today 40m -en` estimates how much you can fit into a session. | `natahgasa -en` shows the timestamp, quantities and materials. |

The plan uses sample progress. The shop card shows a community snapshot from December 28, 2026. Check this week's prices in the game before spending resources.

**You control what other people see.** Plans accept 5–180 minutes. Durations are estimates. A group plan uses public information by default. Add `mine` to include selected personal goals in that chat, or ask in private. Use `public` to omit personal records in a direct message. Planning leaves your checklist unchanged. The plugin has no access to your game account or inventory.

## Continue in WebChat

Open a fissure result to filter missions and review subscription conditions before confirming. With the engine configured, open the comparison workbench from a damage or screenshot calculation and compare two builds against the same target. Other chats can still receive images or text. Administrators can open the SDJKBOT dashboard from AstrBot's extensions.

## Install or upgrade

Use Python 3.10+ and AstrBot 4.x. The dashboard requires 4.24.1 or later. The 4.30 series is recommended for chat views. Search for **Warframe SDJKBOT** in the marketplace and check the listed version. This guide describes 1.6.2.

1. Keep a copy of the working plugin, its settings and `data/plugin_data/astrbot_plugin_warframe_sdjkbot/`. Enable one plugin for this command set at a time. Keep separate data directories when changing editions.
2. Install the **plugin ZIP** through AstrBot. For manual installation, put `metadata.yaml` directly inside `data/plugins/astrbot_plugin_warframe_sdjkbot/` and run `python -m pip install -r requirements.txt` in the host's Python environment from that directory.
3. Reload, send `wfhelp -en` and `timers -w -en`, then check the timestamps in the admin panel under **Data → Data sources**. Repeat a familiar command after upgrading. To roll back, disable the plugin, restore the matching version and backup, then enable it again.

Upgrades from 1.5.0 keep the plugin ID and the classic default. Existing language and Wiki packs have independent versions. On-demand downloads are enabled by default. New installations keep damage, build and Riven recommendations, screenshot reading and screenshot damage calculations off until configured.

## Languages, fonts and Wiki descriptions

English and Simplified Chinese are included. A suffix such as `-en`, `-cn` or `-tc` takes precedence over the chat and global settings. An admin can use `.language en` to set a chat default and `.language default` to inherit the global setting. The dashboard language is independent.

For Traditional Chinese cards, install **both** the language and font packs in **Maintenance**. Test with `fissures -tc`. For offline installation, open **Resource packs and offline import**. The panel shows the target version, filename and SHA-256.

| Purpose | Expected file | Release |
| --- | --- | --- |
| Traditional Chinese text | `locale-tc-1.1.1.zip` | [assets-v1.2.1](https://github.com/skyti1437/Warframe-SDJK-Assets/releases/tag/assets-v1.2.1) |
| Traditional Chinese fonts | `fonts-tc-1.0.0.zip` | [assets-v1.1.0](https://github.com/skyti1437/Warframe-SDJK-Assets/releases/tag/assets-v1.1.0) |
| Full Wiki descriptions | `wiki-intro-1.0.1.zip` | [assets-v1.2.1](https://github.com/skyti1437/Warframe-SDJK-Assets/releases/tag/assets-v1.2.1) |
| Extended Simplified Chinese fonts | `fonts-sc-enhanced-1.0.0.zip` | [assets-v1.0.0](https://github.com/skyti1437/Warframe-SDJK-Assets/releases/tag/assets-v1.0.0) |

![Resource panel showing the installed version and checksum](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/packs-en.png)

Select a pack and install it online, or download the exact release attachment. Keep the original filename and contents. Choose the local ZIP, confirm the import after validation, then refresh the status. If validation fails, download the expected attachment again. The repository source ZIP cannot be used as a resource pack.

## Customize your cards

Keep the current dashboard and choose Atlas, Void or Prism from the [card skin directory](https://github.com/skyti1437/Warframe-SDJK-Skins/tree/main/packs). Download just the desired ZIP. Select the default again to restore the original Orokin cards.

Open **Appearance** and preview the 30-fissure example to check the table, then check section order on the timers card. Apply when ready. Layouts keep separate palettes and share this installation's background and clan badge. Long cards can extend the colors at the lower edge of the background.

- Use the base skin ZIP importer for a registered layout.
- Use the style importer for a shared JSON preset or a style ZIP. JSON needs an installed layout. The ZIP can include a verified base skin.
- Exports omit uploaded artwork and exclude the signature by default. A download link works once for 90 seconds. Export again if it expires. Reopen a stale panel after a reload or another administrator's save.

## Design a layout in Interface workshop

In **Create → Start from the card library**, search by name or command and select cards across collections. There are dedicated fields for 51 commands, depending on the reply. Try Tenet and Coda together, then adjust the weapon, element and bonus columns. Each new draft gets its own ID. Fill in the author and license before sharing.

Open **Appearance → Interface workshop v2 → Guide** and select **Open tutorial draft**. Group fissures by planet, move the faction label and preview 90 missions. Orbital Beacon and Ivory Index are also available as full starting points. Previews use synthetic data.

1. Import a layout ZIP or edit the fields, heading artwork and colors. Use **Export selected layouts** to share a single card. The export includes referenced artwork and credits. It excludes your personal background, clan emblem and chats.
2. Choose **Review & install**. Check the scope, author, license and digest. In **Library**, select the fissure card and apply it. Try `fissures -t` for an image, `fissures -w` for text or `fissures` for a supported WebChat view. Filtering a mission requires a separate confirmation to subscribe.
3. Use **Undo last change** or **Restore defaults** to return to the built-in interface. Removing a pack clears undo history. An update with the same ID needs a fresh selection of targets.

Orokin supports fissure watch and build comparison. The workshop lists any unsupported views before installation. Both editions can rearrange the dashboard, navigation and data sections. Layout packs contain declarations and optional PNGs. They cannot add actions or grant permissions. Check the author and artwork before sharing. Registered skins, styles and language packs keep their own importers.

## Check the source before acting

- **World state** shows its last successful read and the channel used under Data. If a section is missing, try its own command. When a local HTTP proxy assigns built-in hosts addresses in `198.18.0.0/15`, verify its DNS configuration before considering `builtin_proxy_dns`. Keep the private-network guard enabled.
- **Tenet, Coda, Acrithis and Natahgasa** rely on community updates. The Wiki, WFHelper and [bot-data snapshots](https://github.com/skyti1437/Warframe-SDJK-Bot/tree/bot-data) may share a source. Natahgasa resets on Monday at 00:00 UTC. A countdown alone cannot confirm new stock. Refresh to check for corrections. Unchanged records keep their original timestamp.
- **Markets** show asking prices. Check the timestamp, rank and seller status. Use `-r` for whisper text and confirm the listing in the game.
- **Simulations and build recommendations** require the [separate damage engine](https://github.com/skyti1437/warframe-damage-engine). Have an administrator check service compatibility and game data, then enable the desired commands. Run a fresh calculation after changing engines. Screenshot reading needs its own setup.

## Subscriptions and time zones

A group admin can use `.enable push` in a conversation that permits proactive messages. Then try `subscribe help`. Check the display time zone for weekly filters. Daily digests use `digest_timezone` separately. Schedule one with `.digest on 08:00` and cancel it with `.digest off`.

## Troubleshooting

| Symptom | Try first |
| --- | --- |
| Help gets no response | Mention the bot, send `wfhelp -en` and check wake rules and per-chat settings |
| Missing images or buttons | Compare `fissures -w -en` and `fissures -t -en`, then check the platform's image and Markdown support |
| Missing glyphs | Check both the language and font versions in Maintenance |
| Yesterday's stock after reset | Check the original timestamp and allow time for community updates |
| ZIP rejected | Match the file to the correct importer for resources, skins or shared styles |

[Report a problem](https://github.com/skyti1437/Warframe-SDJK-Bot/issues) with the plugin and AstrBot versions, platform, language, steps and expected result. Replace personal command arguments with sample values. Crop screenshots and share only relevant error lines. Remove account and chat IDs, QR codes, tokens, private addresses and local paths. Keep full logs and configuration backups private.

<details>
<summary>More commands and aliases</summary>

## Common commands

English command words are matched only as **the first word** of a message (so `what is the news` is not a command). Chinese commands keep their usual behaviour. Each line lists the English words; the Chinese word works too.

| Group | English commands | What it does |
| --- | --- | --- |
| Cycles and daily | `timers` `cetus` / `cycle` / `cycles` `bounty` / `bounties` `fissure` / `fissures` `sortie` `archon` / `archonhunt` | Open-world cycles, bounties and rewards, fissure list |
| Missions and rotations | `arbi` / `arbitration` `arbtable` `eda` / `deeparchimedea` `eta` / `temporalarchimedea` `descendia` `incursions` `vstorm` / `voidstorms` | Arbitration, Deep and Temporal Archimedea, weekly rotations |
| Shops | `baro` / `voidtrader` `natahgasa` `darvo` / `deals` `acrithis` `sp` / `steelpath` `slivers` / `palladino` `varzia` `primevault` `clanwk` / `clanrewards` `wfsales` / `flashsales` | Trader stock and arrival, Steel Essence shop, Prime Resurgence exchange and vaulted items, weekly offers |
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

</details>

<details>
<summary>Subscriptions, platforms, image recognition and settings</summary>

## Subscriptions

For official QQ bots, including webhooks, the group owner must allow the bot to initiate messages. If the panel is waiting for a group after AstrBot restarts, mention the bot and send `wfhelp` there. Saved alerts and briefings wait for the group to be recognized. Delivery also depends on platform permissions and available quota.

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
| `default_language` | Display language when the chat has none: `cn` (default), `en` or `tc` with its language pack |
| `display_timezone` | Time zone for replies, cards, notifications, the admin panel and subscription windows. Defaults to the AstrBot runtime's system time zone. Fixed offsets such as `UTC+10:00` and `UTC+05:30` are available. |
| `worldsource` | World state source: `de` = DE official (default, supports multi-mirror failover via `de_worldstate_url`) / `warframestat` = community mirror |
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

</details>

## Offline checks

Use a full source checkout and Python 3.10 or later, preferably in a virtual environment. Both editions ship the same tests, fixtures and verification tools in their source repositories. Installation archives contain runtime files only.

```sh
python -m pip install -r requirements.txt -r scripts/requirements-dev.txt
python -B tests/test_distribution.py --projected
python -B tests/test_core_boundary.py --each
python -B scripts/run_checks.py all
```

- The distribution check covers plugin identity, views, 66 commands, 132 examples, player tools, short-session planning, data sources and style sharing.
- The boundary check loads each business module independently with the interface unavailable.
- The full check reports regression and data health results separately. Replace `all` with `regression` for code checks alone. Install Node.js and Chrome or Chromium for interaction and layout tests. Set `SDJK_AUDIT_PACKS` to a directory of offline asset packs for language and font checks. Review any skipped checks in the report.

The fixtures use temporary directories and do not require game credentials. Include the output mode (text or image) when reporting a test problem.

## Privacy

- The plugin runs on your AstrBot instance. Queries contact the relevant data sources. If you enable remote recognition or calculation, check how the selected provider handles the data it receives.
- Runtime data (group settings, subscriptions, appearance, render cache) is written to `data/plugin_data/astrbot_plugin_warframe_sdjkbot/` and never enters the repository.
- With model-based reading, screenshots you send are passed to the model provider configured for that task. With local OCR enabled, riven reading stays on the plugin machine and never falls back to a model.
- Images in chat are fetched with size, timeout and redirect limits; QQ headers are sent only to QQ hosts.
- Failed build reads are **not saved** unless `scan_debug_save` is on (at most 3 images in `scan_debug/`).
- Only dashboard admins can open the admin panel; chat and subscriber IDs are masked by default.

## AI notice

The plugin contains no model and holds no API keys. Screenshot reading uses the multimodal models you configure in AstrBot; Q&A-style questions go through AstrBot's own LLM and knowledge base, not this plugin. Most of the code was written with AI assistance: the author (Sky) provided requirements, screenshots and test feedback, and AI wrote code, checked data and wrote tests and documentation.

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

## License and fan work notice

- **Code**: GPL-3.0 (see `LICENSE`).
- **Wiki-derived data** listed above: CC BY-NC-SA 3.0. Third-party MIT notices for WFCD/warframe-items and calamity-inc/warframe-public-export-plus are reproduced below.
- The **plugin icon** adapts `LotusEmblemIcon` from the official Warframe Fan Kit in silver and slate on a transparent background. The original artwork is © Digital Extremes. This non-commercial fan project is independent of Digital Extremes and has no official endorsement.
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
