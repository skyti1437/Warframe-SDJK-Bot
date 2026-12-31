# Warframe SDJKBOT changelog

[简体中文](https://github.com/skyti1437/Warframe-SDJK-Bot/blob/main/CHANGELOG.md) · **English**

## v1.6.2

- Arbitration schedules are saved locally and refreshed weekly. Queries use the saved schedule while it still covers the current time. If the first download fails, the next query can retry immediately.
- The plugin preloads the item and Riven weapon catalogs at startup and reuses them after a reload. A forced refresh fetches fresh data. Timers, alerts and calendar queries only load the item catalog when they need a missing name.
- Fixed missed replies to `/帮助` and `/wfhelp` when a submenu used the same command. AstrBot still handles `/help`.
- Alerts and daily briefings now check the profile assigned to the destination chat. Disabling the plugin in that profile pauses delivery and keeps existing subscriptions.

## v1.6.1

- Fixed a daily briefing that could appear sent before AstrBot recognized the QQ group after a restart. Subscriptions are retained. If prompted in the dashboard, mention the bot and send `wfhelp` in that group.
- Official QQ bots and webhooks can mention the members who subscribed to an alert. Group permissions stay in place. Adapters that disallow proactive messages will not attempt delivery. Members can still check and cancel their subscriptions.

## v1.6.0

**Orokin remains the default. You can now switch card layouts without changing plugins.**

- Use **Appearance → Interface workshop v2** to create, preview and share layouts for cards, existing views and the dashboard. Apply them individually and undo the last change. Atlas, Void, Prism and shared styles keep their original import path.
- Cancelling a background task during a retry clears its next run time and keeps the last failure for diagnosis.
- Search across collections and customize dedicated fields for 51 commands. Add or remove cards without losing your draft’s theme. Long headings now adapt to the available width.
- Import Atlas, Void or Prism in Appearance → Card skins. Preview a long fissure list and the timers card before applying. The dashboard, commands and subscriptions stay in place. Shared styles exclude uploaded images and omit the signature by default.
- Plan a session with `today 40m`. Group plans use public information by default. Adding `mine` shares the selected personal goals in that conversation.
- Queries for Natahgasa, Acrithis, Tenet and Coda now fetch missing or expired data on demand. Natahgasa shows quantities per offer and can pick up price corrections within the week. Unverified updates keep the previous timestamp. A weekly reset marks old data as stale.
- Fixed missed Tenet or Coda alerts after a malformed rotation recovered. One unavailable source no longer stops other shop checks. Timers keep their place when data is missing.
- Chinese help buttons now wrap across rows on QQ. In QQ groups, confirm the filled command to send it. Loadout comparisons stay visible when an explanation times out or is cancelled.
- Shops, weapon rotations and expiring events in the digest now show a single countdown. Snapshot dates and rotation intervals remain visible.
- Simplified Chinese results now show translated names once. English replies and explicit translations retain English names. Short open-world timers retain seconds. Traditional Chinese lookups show identical translations once while retaining distinct meanings.
- Under Maintenance, install Traditional Chinese, fonts and Wiki descriptions online or import the exact release ZIP. Check the active and target versions after import.

## v1.5.0

**Natahgasa Weekly Shop, 6 New Player Tools, Dual-Source Market & Loadout Upgrades (66 Main Commands)**

- **Natahgasa Weekly Shop**: Added `natahgasa` / `natahgasa refresh` to view weekly wares, pack quantities, material costs, observed update dates, and Monday 00:00 UTC reset countdowns (stale snapshots are clearly labeled without auto-shifting), integrated into the weekly checklist and help index.
- **6 New Player Utility Commands (Original Orokin Card Style)**:
  - `drops` / `mod`: Search item, relic, and mod drop sources and shop locations against the 45.0.4 drop tables.
  - `wfplan`: Plan relic farming routes by target gear, squad size, rounds, and Void Traces with optional live fissure and price lookups.
  - `checklist` & `today`: Per-player daily/weekly tracker (16 tasks total: 5 daily + 11 weekly, including Natahgasa) and aggregated daily digest.
  - `foundry` & `mastery`: Track Prime/equipment part inventory, missing parts, and personal mastery completion.
- **Market, Riven Dual-Source & Trend Charts**: `wm` prioritizes buyout listings and in-game online sellers with page-aligned IGNs and `/w` whispers; `wr` adds an opt-in Riven.Market dual-source toggle (`riven_market_enabled`, off by default); `xh` adds `-r` filtering and pagination; `trend` adds per-rank price curves with Orokin-style volume bars; added Sagek Prime riven evidence and Traditional Chinese multi-form riven mode resolution.
- **Progenitor Bonus Replay & Loadout Compare Upgrades**: Manual `damage` commands now normalize and replay Kuva/Tenet/Coda progenitor bonuses against the standalone engine catalog; `loadout-compare` enforces MOD family mutual-exclusion locks in both UI and backend with dark-mode support, verified v3/v31 engine scope checks, and Atlas/Gara base cast notices.
- **Performance, Subscriptions & Network**: Faster lossless PNG card encoding, precise `#<8-hex>` single-subscription cancellation for `subscribe`, and an opt-in Fake-IP / system proxy compatibility toggle (`builtin_proxy_dns`, off by default).

## v1.4.9

**WebPanel Warmup Auto-Recovery, Command & Button Fixes, and Push/Chart Stability**

- **WebPanel Startup Warmup Recovery & Layout**: Startup warmup degradation badges now clear automatically once subsequent background polls or manual refreshes recover all checks instead of staying stuck; widened desktop background status columns to prevent vertical text wrapping and removed duplicate Chinese detail lines in English and Traditional Chinese UI modes.
- **Command & Interactive Button Fixes**: Watch subscriptions (`subscribe` / `蹲`) now reject zero-duration inputs (`0h` / `0小时`) with a helpful hint instead of creating permanent subscriptions; fixed 5 English riven stat quick-query buttons (`Heat`, `Additional Combo Count Chance`, `Heavy Attack Windup Speed`, `Critical Chance for Slide Attack`, `Magazine Reload While Holstered`) so they resolve cleanly; routed `rank refresh riven` to riven rankings instead of full market crawls; and filtered empty symbol-only relic queries from returning noisy suggestions.
- **Push, Rendering & Data Resilience**: Hardened Baro Ki'Teer and Void Fissure push checks alongside Arbitration node, Ducats board, and community snapshot parsers against malformed entries so single bad rows no longer abort batches; fixed trend chart Y-axis bounds on negative ranges and preserved tier colors on Arbitration rating cells marked with the full-width low-sample marker `＊`.

## v1.4.8

**Update 45.0.3–45.0.5 Hotfix Data Sync: Official Drop Rates & Shotgun Chipflip Rework**

- **45.0.4 Official Drop Tables**: Synced to DE's `16 December, 2026` official drop tables (114 drop-chance updates, including doubled Sump Elite `Caustic` mod drop rates, increased Fornax `Sensate` and Weak Point mod rates, and syndicate augment updates), while keeping historical `Meso V20` lookup alongside active `Meso V21`.
- **Shotgun Chipflip Rework & 45.0.3 Arcane Name Compatibility**: Updated `Shotgun Chipflip` (`霰弹·逆转`) to its reworked `45.0.4`/`45.0.5` stats (`+150% Critical Hit Chance` on Weak Point hits and `+150% Critical Hit Damage` on Non-Weak Point hits for `5s` across `8→3` pellets) and synced `Primary Debilitate` (`主要·衰变`), keeping legacy Chinese aliases (`霰弹枪逆转`, `主要·衰弱`) working seamlessly.
- **No Asset Pack Reinstall Needed**: Fully compatible with existing `assets-v1.2.1` packs (`wiki-intro 1.0.1`, `locale-tc 1.1.1`, and font packs).

## v1.4.7

**Fornax Dual-Route Fix, 45.0.2 Star-Chart Factions & Alerts, and 45.0.2 TC / Wiki Asset Pack Updates**

- **Fornax Bounties & Compact Chip Counts**: Fixed Fornax hub rotation offsets and added dual-route display for **Lastbloom Lounge** (Direct / Chained), while keeping the 5.5-minute speedrun objective intact. Large bounty pool quantities (such as Fornax Chips) now display compactly (`100K × Chips` / `65K × Chips`, `10万 × 筹码`, `10萬 × 籌碼幣`).
- **45.0.2 Star-Chart Nodes, Fissure Factions & Alerts**: Refreshed official node names for Mars, Mercury, and `Eris Mortem` (with old and community name lookup compatibility across fissures and arbitration). Restored missing fissure factions across 29 star-chart nodes (Fornax `Fornax Drowners`, Perita `Sump Dazannah`, Höllvania `Scaldra` / `Techrot`, Dark Refractory, and Earth `Saya's Visions`). Added universal Warframe blueprint recipe resolution (fixing `Caliban Blueprint` and 120+ Warframe main blueprints showing as uncataloged) and compact alert credits (`10K cr` / `1万现金` / `1萬現金`).
- **45.0.2 Asset Packs & Drop Table Sync**: Added `45.0.2`-compatible Traditional Chinese locale pack `1.1.1` and Wiki intro pack `1.0.1` (`assets-v1.2.1`), resolving all 12 missing Fornax TC reward names and official Tau compound element labels (`束縛` / `鑽鑿` / `撕裂`)—existing pack users can update directly from the asset panel or automatic updates. Refreshed official DE drop tables (`10 December, 2026`) and improved resource cleanup on plugin hot-reload.

## v1.4.6

**Update 45.0.2 Hotfix & Data Sync, Tau-Physical Coalescing, and Automatic Engine Upgrades**

- **45.0.2 Relic Hotfix**: Reverted `Axi B13` (Carrier Prime) and `Meso V19` (Wyrm Prime) back to Blueprints with 4-part farming plans and Perita drop locations; added active `Meso V21` (`Lex Prime Blueprint` in common slot) while retaining `Meso V20` for existing inventory lookup.
- **45.0.2 Weapons, Mods, Arcanes & Tau-Physical Coalescing**: Synced 14 newly added weapons (`Rauta Prime`, `Vitrica Prime`, `Vondar`, `Dabormu`, `Rain & Shine`, `Corecracker`, etc.), 40 reworked physical mods, 23 new weapon mods (`Sensate`, `Caustic`, `Focus Fire`/`Crack Shot`/`Overkill`, `Kinbound`, etc.), and 13 weapon arcanes (including `Primary Darkshot`, `Shotgun Chipflip`, `Secondary Dauntless`, `Melee Scourge`), with slot-order Tau-physical coalescing (`Bind` / `Marrow` / `Rend`) in both local calculator and engine display.
- **Decoupled Standalone Damage Engine Upgrades**: Online install and manual import now support versioned snapshots (`45.0.2` and future game updates) via `releases/latest`, allowing seamless engine upgrades without plugin updates.

## v1.4.5

**Update 45: Tau Fornax (Fornax Alliance) bounties and official 45.0.1 localization**

- Added **Fornax (Fornax Alliance)** syndicate bounties and watch subscriptions: displays all 3 hubs (**Manifold 90-BF**, **Elder Rustgarden**, and **Lastbloom Lounge**) across 4 difficulty tiers (Lv 70-75 to 100-105, 12 bounties total) with live mission types, challenges, objectives, and full reward pools (including **Brysko** part blueprints, Fornax Alliance cards, and regional resources). Supports `bounty fornax`, `bounty tau`, `熔城`, `熔城联盟`, `焚市`, and `subscribe bounties fornax racket`.
- Synced official DE `45.0.1` localization across nodes, mission types, factions, challenges, and items: all 12 Fornax and Perita star-chart nodes, new mission modes (`Racket`, `Mayhem`, `Convoy`), new factions (`Fornax Drowners`, `Sump Dazannah`), and new gear/arcanes/mods (`Vondar`, `Dabormu`, `Rain & Shine`, `Corecracker`, `Arcane Glacier`, `Arcane Excision`, `Arcane Rapport`, `Primary Darkshot`, etc.) now render with official names in fissures, bounties, drop lookups, translations, and search.
- Updated the bundled CJK font subset for all new `45.0.1` characters and synchronized the admin WebPanel command descriptions with Fornax / 熔城 search keywords.

## v1.4.4

**AstrBot runtime API compliance fix (includes all v1.4.3 Update 45: Tau updates)**

- Aligned runtime logging and path resolution with AstrBot plugin guidelines: removed direct stdlib `logging` imports while keeping HTTPX sensitive URL log suppression intact, and prioritized official `astrbot.api` helpers for plugin data and temp paths.
- Includes all v1.4.3 Update 45: Tau updates (official 09 December, 2026 drop tables & Tau Fornax bounties, 40 new relics for Kullervo Prime / Rauta Prime / Vitrica Prime / Prime Legends, built Sentinel farming plans, base-to-Prime alias resolution, and `TauNode*` / `Convoy_defense` live fissure fixes).

## v1.4.3

**Update 45: Tau first-wave drop tables & relics, built Sentinel farm planning, and live fissure fixes**

- Synced official drop tables through 09 December, 2026, including Tau Fornax bounties and 40 new U45 Void Relics (839 relics total, 58 currently droppable): supports **Kullervo Prime** (Lith A14 / Meso S16 / Neo A17 / Axi K14), **Rauta Prime**, **Vitrica Prime**, **Prime Legends** relics, and new U45 drops such as **Brysko**, **Vondar**, **Dabormu**, and **Sensate**.
- Adapted farming plans for Prime Legends built Sentinel relics (`Axi B13` Carrier Prime, `Meso V19` Wyrm Prime): whole-item `farm` queries plan directly to the built Sentinel relic instead of listing legacy parts or a vaulted blueprint, while keeping per-part queries intact and adding Perita regular missions (including `Convoy`) to recommended farming spots.
- Improved alias and part-source lookups: `farm` and `relic`/`parts` queries now extend base Warframe aliases to their Prime counterparts and strip trailing `p`/`prime` suffixes; narrow-source relics (such as Perita-only or Railjack caches) display their actual drop locations on `parts` cards instead of generic era spots.
- Fixed Update 45 live Void Fissure and community-fallback display: prevents unlisted `TauNode*` internal keys from leaking into node or faction columns and formats underscore mission codes such as `Convoy_defense` cleanly.

## v1.4.2

**Dual-stack network fallback, Windows Riven OCR install, and loadout wait fixes**

- Improved dual-stack network reliability: direct public requests try IPv4 first, automatically fail over to IPv6 on connection errors or HTTP 403 responses while sticking to whichever address family succeeds (with automatic switchback if it later fails), and fall back to the community world state snapshot if both fail.
- Fixed Windows local Riven OCR wheel file-size verification so dependency installation is no longer blocked.
- Extended the standard loadout build wait timeout to 630 seconds to match the standalone damage engine's 600-second standard budget and prevent premature timeouts on complex builds.
- Fixed file permissions for saved public rotation and static game caches to avoid permission errors across host or multi-process setups.

## v1.4.1

**Admin panel compatibility, display text, and world state fixes**

- Fixed the admin panel entry order and duplicate entries. In AstrBot 4.29.4, a single admin panel entry appears first. On AstrBot 4.30, supported chat results can open Fissure Watch and Loadout Compare.
- Shortened background task status text and selected card notes in Simplified Chinese, English, and Traditional Chinese. Healthy tasks show “Healthy,” and problems still show their cause. Task cancellation is visible on Python 3.10. Ranking, Baro, relic opening, and Valence cards retain the guidance needed to use them.
- Improved world state errors. A DE access denial (HTTP 403) and an expired community snapshot now have distinct messages.

## v1.4.0

**AstrBot v4.30 interactive player views, 4-platform Local Riven OCR, QQ private price card prototype, and security hardening**

- **AstrBot v4.30 interactive player views**:
  - Added the **Fissure Filter & One-Click Watch** view (`fissure-watch`): filter active fissures by T1–T6 / Normal / Steel Path / Void Storm in supported ChatUI clients, auto-hide expired rows, refresh live data, and create watch subscriptions in one click while showing the equivalent copyable command for QQ groups; legacy hosts and non-interactive platforms continue receiving the standard card output.
  - Added the **Loadout Compare Workbench** (`loadout-compare`): launched from `damage` or `scandamage` results with your confirmed build as A, letting you edit B's 8 standard Mod slots and re-simulate both sides under identical conditions on the standalone engine to compare per-shot damage, window damage, and window DPS deltas, with optional on-demand AI explanation and cancellation.
  - Shipped synchronized `views/sdjk/index.html` and `pages/sdjk/index.html` admin panel entrypoints so both AstrBot v4.30 and legacy hosts open the admin panel reliably.
- **4-platform Local Riven OCR auto-deploy**:
  - Added locked wheel manifests for **macOS 14+ Apple Silicon (`darwin-arm64`)** and **Linux ARM64 (`glibc 2.28+`)**, completing 4-platform 64-bit CPython 3.12 one-click deployment alongside Linux x86_64 and Windows x86_64 (25 wheels + 3 shared models per platform with size & SHA-256 verification).
- **Standalone Rust engine v1.4.0 support (`portable-rust-9bc35f7acbe6f2d9`)**:
  - Admins can upgrade directly from the **Damage Engine** panel to the new 4-platform Rust release featuring Battacor / Trumna / Trumna Prime kill-charge alt-fire, Simulor / Synoid Simulor / Mutalist Quanta orb mechanics, Zymos explicit child-spore contact mode, deterministic multi-threaded optimization (`WF_OPTIMIZE_THREADS`), and request cancellation.
- **QQ private price card prototype**:
  - Added `wm 私览 <query>` to send price quotes via native QQ private rich cards once allowlisted HTTPS detail and cover URLs (`qq_price_detail_url` / `qq_price_cover_url`) are configured, safely falling back to private plain text when unconfigured without affecting standard `wm` flows.
- **Security & reliability hardening**:
  - Added atomic subscription upsert deduplication and per-user (5) / per-group (60) quotas, proxy redaction, engine network policy validation, and concurrency guards across scan/compare tasks.

## v1.3.9

**Cross-platform standalone Rust engine (Windows added), opt-in damage commands, Traditional Chinese OCR upgrade, and AstrBot v4.30 alignment**

- **4-platform standalone damage engine & smaller plugin package**:
  - Added native **Windows x86_64** support (statically linked CRT, no VC++ Redistributable required) to the standalone Rust damage engine alongside Linux x86_64, Linux arm64, and macOS arm64, with one-click panel installation and independent hot updates.
  - Removed legacy bundled precomputed tables that became stale across engine updates, reducing the marketplace package from ~9.2 MB to ~6.8 MB.
  - Unified all damage calculations onto the standalone Rust engine and retired the legacy built-in Python estimator. On fresh installs, the 4 engine-backed commands (`damage`, `scandamage`, `loadoutrecommend`, `riventraits`) are **disabled by default** in **Command Switches**; enabling any of them before installing the engine opens a prompt guiding admins to the **Damage Engine** page (existing legacy configs migrate smoothly).
- **Local Riven OCR & Traditional Chinese recognition upgrades**:
  - Added **Windows x86_64 (CPython 3.12)** one-click auto-deploy for Local Riven OCR, added 4 recognition modes (including local-first with cloud fallback), streamlined the panel setup to 2 steps, and deduplicated unsupported-platform notices.
  - Upgraded official Traditional Chinese riven and loadout OCR to resolve directly to canonical English IDs across all 51 riven stats, fixing long-stat wrapping, duplicate-line misreads, and footer anchors; `riventraits` cards now display key reference arcane/mechanic drivers.
- **AstrBot v4.28 → v4.30 alignment & reliability fixes**:
  - Fixed group policy, subscription quota, and daily digest isolation under AstrBot `unique_session` while preserving existing archives.
  - Aligned with AstrBot v4.30: localized sidebar view title, masked `damage_engine_token` input, single-select labels/subtitles, dynamic host theme color tokens, and literal QQ active progress messages.
  - Fixed 12 world-state expiry window, rotation/Baro/valence, and trilingual subscription edge cases; hid the `loadoutrecommend` button on `analysis` cards when build recommendations are disabled; significantly sped up startup warmup and card rendering.

## v1.3.8

**Update the standalone Rust damage engine from the admin panel**

- The **Damage engine** page now offers **Check for engine updates**. In Full Simulation mode, admins can install the Rust bundle for their host. The update takes effect after verification and a successful startup check. If the update fails, the previous engine resumes. Linux x86_64, Linux arm64, and macOS arm64 are supported.
- Riven analysis, build recommendations, and trait recommendations use caches and precomputed results that match the running engine. If the installed engine has no matching precomputed results, the plugin calculates them live. The first query can take longer.
- After installing this plugin version, admins can install compatible engine updates from the panel without updating the plugin.

## v1.3.7

**Official Traditional Chinese Language/Font Packs, Trilingual Visual Polish & Package Slimming**

- **Traditional Chinese support (optional official packs)**: Added Traditional Chinese language and companion font packs built directly from DE's official Traditional Chinese client terminology (no automated Simplified-to-Traditional conversion). Choose Simplified Chinese, English, or Traditional Chinese on first setup in the admin panel, or install the packs anytime from the header or Maintenance view; supports per-chat `.language tc`, per-message `-tc`, and common Traditional Chinese command aliases, with independent panel and chat reply languages.
- **Smaller install footprint & on-demand packs**: Bundled cards now ship a compact SC Regular subset covering 3,500 common Han characters plus card vocabulary, while the enhanced SC Regular/Bold pack and full bilingual Wiki article pack can be downloaded or imported on demand in the admin panel. Without the Wiki article pack, Wiki lookups still return structured cards across 7 categories (Warframes, weapons, Mods, Arcanes, Relics, drops, and gameplay); user fonts live in the plugin data directory and persist across updates.
- **Trilingual card styling, layout & data alignment**:
  - Unified color semantics and layout across all 59 commands in Simplified Chinese, Traditional Chinese, and English: removed unintended highlighting and inline chips from cycle words, boss names, Conclave challenges, ordinary reward rows, and footnotes; added unified physical/elemental/Void coloring on damage and build panels, aligned English two-column KV layouts, layered news list styling, and mission-type highlights on Synthesis targets;
  - `timers` now shows live status for all 5 open-world cycles; Riven analysis, stat ranges, and splicing now strictly separate weapon classes (Rifle / Pistol / Shotgun / Melee / Archgun); `wm` / `wr` price filters support lower bounds and ranges; `rank` clearly separates warframe.market rankings from DE weekly Riven rankings; `ducats` supports trilingual tier shortcuts (`primejunk` / `100` / `45` / `15`); added missing Simplified Chinese event descriptions, English Void Storm Proxima regions, and stable Varzia relic sorting.
- **Build scan, damage recalculation & push reliability fixes**: Fixed physical conversion Mod stacking and base-panel inference in build scans as well as `scandamage` max-Galvanized recalculation using confirmed Mods and ranks; fixed failure backoff for Steel Path, Varzia, 1999 Calendar, and Nightwave push tasks, atomic group config writes, and localized validation errors in the Settings panel.

## v1.3.6

**Pure-Rust Standalone Damage Engine & 3-Platform Support (Version Bump Note)**

- Upgraded the full-simulation damage engine to a pure-Rust standalone binary package (`portable-rust-535ed49f5a51149d`) supporting **Linux x86_64, Linux arm64, and macOS arm64**, completely removing the host Python 3.12+ requirement (Python 3.10+ environments can now download and run it directly). Because the plugin adds standalone binary package verification, 3-platform auto-download, and legacy upgrade handling (and the plugin marketplace publishes updates on version changes), this release bumps to `v1.3.6`.
- Significantly improved cold-start time, build search, Riven analysis, trait matrix generation, and damage recalculation speed while reducing resident memory usage; scoring formulas and bundled reference tables remain fully identical, so existing Riven and build caches require no rebuild.
- **In-place legacy upgrade**: Admins running the previous Python standalone engine can click **Upgrade to pure-Rust engine** in the admin panel under **Damage engine** to swap in place (checksum and startup probes run automatically before switching, preserving the previous install if anything fails). Unupgraded legacy installs continue to work normally.

## v1.3.5

**World State, Community Source Parity & DE Multi-Mirror Failover**

- Brought the community source (`warframestat.us`) into full display parity with the official DE worldstate feed: added Plains of Eidolon camp bounties A/B/C, Orb Vallis 8-tier bounties and Cambion Drift Isolation Vault labels, all 12 Conclave challenge names, full 1999 Calendar mission/override/birthday localization, and unified news ordering, Void Storm ordering, Sortie node levels, Invasion construction progress, and card footer source tags.
- Added `oracle.browse.wf` calibration for the Zariman cycle on the community source, restoring both faction display and accurate countdowns (official DE worldstate supplies these directly without extra requests).
- **Official DE worldstate URLs** now accept multiple comma- or newline-separated mirror URLs with ordered failover: if one mirror fails, times out, hits rate limits, or serves stale data, the plugin automatically tries the next mirror, falling back to the community source only when all mirrors fail; the admin panel now supports multi-URL editing and per-mirror probing.

**Query & Calculation Improvements**

- Improved long-magazine reload cycle accuracy and forma/polarity slot solver precision, significantly accelerated trait/weapon lookup and card background rendering, and reduced resident memory usage.
- Added concurrency queueing and timeout budgets for build scanning and build recommendation; added chunked transfer and bilingual prompts for local OCR.

**Bug Fixes**

- **World state & cycles**: Fixed silent fallback to untranslated single endpoints when the community bundle failed; fixed inaccurate Zariman faction/countdown on the community source; fixed Earth, Orb Vallis, and Duviri cycle drift against official state; fixed 1999 Calendar override English fallbacks, empty error cards, and Archimedea footer attribution; fixed slow failover when DE hit HTTP 429 or single-section errors.
- **Command parsing & cards**: Fixed false triggers from English Void terms and casual chat; fixed Requiem mod *Oull*/*Eterna* recognition, `-zoom` negative stat lookup in `wr`, and English/short **Omnia Fissure** filters; fixed price trend chart timezone offsets, oversized fissure images, and truncated Archimedea/Clan reward descriptions.
- **Market & relics**: Fixed a single malformed order breaking an entire market card; fixed stale set-part refreshes, bundle buy recommendations, missing-part hints, and edge-case classification in relics/Prime Vault/Varzia.
- **Subscriptions & push**: Fixed ambiguous `subscribe cancel` deletions and missing English cancel candidates; fixed missed, duplicate, or double-decremented pushes during plugin hot-reload, delivery timeouts, or chunked message failures; fixed occasional shutdown/queue stalls and stale cache hits after runtime data refreshes.
- **Build scan, damage & admin panel**: Fixed corrupt or oversized images blocking subsequent scans and concurrent scan cross-talk; fixed long-magazine reload drift, suboptimal polarity slotting, and unvalidated Arcane rank replay in full simulation (with automatic engine recovery); fixed panel overview crashes on corrupt snapshots, leftover cache after switching data sources, background image cropping, and status icon mismatches.

## v1.3.4

**Unified Benchmark Target & Multi-Mode Build / Trait Recommendations**

- Unified the default benchmark across `loadoutrecommend`, `riventraits`, `damage`, and `scandamage` to **Lv 170 Steel Path Thrax Centurion · No Overguard · No Shields · Body · 30 s**, and added the `sp9999` (`百夫长9999`) preset (Lv 9999 Steel Path · Overguard · No Shields · 100% Headshots · Aiming · 180 s). Commands accept overrides such as `overguard` / `nooverguard`, `shield` / `noshield`, `normal` (non-Steel Path), `weakpoint N%` / `headshot` / `body`, plus Arcane and Exilus options.
- Upgraded bundled reference builds and full trait matrices to 3 tiers (standard / Overguard / shielded, 1,483 scenarios per tier), covering ranged Incarnon cycles, melee Heavy Attacks, and Heavy Slams. Trait recommendations default to `3+1-` with `2+1-` toggle, add same-build single/combined element comparisons, and annotate low-ammo and weak-point conditions.
- Ranged Incarnon weapons now default to **Incarnon Cycle** in `loadoutrecommend` (append base fire or Incarnon form to switch), while `riventraits` continues displaying multiple modes side by side on one card.
- Updated Incarnon cycle simulation to use weak-point charging with body-hit sustained fire; 6 headshot-driven weapons (*Knell*, *Knell Prime*, *Dual Toxocyst*, *Zymos*, *Sporothrix*, *Sporothrix Prime* / *Vesper* family as configured) default to `100%` weak-point hits (still overridable).
- When Burston / Burston Prime Evolution II ties between *2-1* and *2-2*, the recommender prefers *2-1* by default.
- Attaching a Riven screenshot to `loadoutrecommend` now auto-fills Exilus and weapon Arcanes, picks the highest-performing variant automatically when unspecified, and adds local Riven polarity icon detection (if polarity cannot be detected, calculation proceeds with matched-polarity halved drain and marks the slot).

**Admin Panel & Experimental Switches**

- Added the **Command switches** page to the admin panel to globally enable or disable any command immediately across all chats; disabled commands are automatically hidden from the help card.
- Marked **Build scan** and **Build scan damage** as experimental and disabled by default (enable them in **Command switches** if needed); improved Arcane rank detection and duplicate-slot validation.

**Cards & Platform Experience**

- Fixed neutral slots being mislabeled as Universal polarity—only Omni-polarity slots display the official Universal icon; improved help card columns and long-line wrapping.
- QQ Official Bot long-running calculations now send passive-reply progress notices with estimated duration and 5-minute reply window reminders.
- Image-attached plugin commands now claim and stop event propagation cleanly so downstream image captioners do not stall group chats, without affecting normal group images.

**Standalone Engine Update**

- Updated the dual-platform full-simulation package to `portable-535ed49f5a51149d` (adding Incarnon weak-point charging, Burston `2-1` preference, and full trait matrix support).

## v1.3.3

**Weapon Builds & Rivens**

- Added **Build recommendation** (`loadoutrecommend` / `配卡推荐`) and **Riven trait recommendations** (`riventraits` / `词条推荐`). Send `loadoutrecommend Braton Prime` for bundled no-Riven reference builds; with the standalone engine installed, attach a single Riven screenshot to compare eligible weapon variants and builds or specify a firing mode. Cards list weapon stats, physical/elemental damage shares, capacity and polarities, Incarnon evolutions, and per-mod removal DPS deltas.
- Bundled no-Riven builds include mod ranks, capacity, weapon stats, Exilus/Arcane slots, polarized capacity, and per-mod removal DPS; full-simulation evolution rows include Evolution I charge requirements and form effects.
- `riventraits` shows all supported modes for a weapon on one card with separate Positive, Negative, and Spliced trait sections, impact/condition notes on negatives, and community selling references. Existing Riven grading continues showing roll ranges, splice tips, and matching listings on the same card.
- Common shorthand variants (such as Prime abbreviations) work across builds, traits, damage, dispositions, Wiki, and market lookups; Riven auctions still query by weapon family.

**Build Scan & Damage**

- Build scan lists per-slot detections and confirmed rank bonuses, showing full-build DPS and per-mod removal deltas whenever calculable. `scandamage` recalculates the latest scanned build in the chat against a different enemy, level, or hit zone, including confirmed Exilus, Arcanes, and panel-verified Incarnon evolutions.
- Damage commands default to the built-in estimator; admins can download and enable **Full simulation** in the admin panel and switch back at any time.
- Melee damage and build-scan cards display per-hit damage, hit count, and attack speed.

**Market Lookups**

- Standard orders, Riven auctions, and Lich/Sister/Coda auctions use consistent status colors: green for **In-game**, blue for **Online**, and gray for **Offline**; online totals combine in-game and web-online listings.
- Removed deprecated Kuva Siphon queries and fixed Kuva Ayanga matching in Lich auctions.

## v1.3.2

**Relics & Fissures**

- Added **Farm planner** (`farm` / `刷`): send `farm Wisp Prime` for a full-set farming plan or add a part name for one component, listing recommended relics, drop locations, rotations, drop chances, active fissures, and drop/Varzia/vaulted status. Added to help and platform command menus.
- `openrelic` / `relicrun` supports the `endless` filter, placing endless ground fissures ahead of fast fissures within the same era. Railjack Void Storms are listed separately, marking Earth/Saturn Proxima Skirmish as fast and Survival/Defense as endless, with improved table alignment for long node names.

**Commands & Platforms**

- Added 14 English shorthand aliases including `eda` (Deep Archimedea), `eta` (Temporal Archimedea), `sp` (Steel Path Honors), `nw` (Nightwave), `rrange` (Riven stat ranges), and `relicrun`.
- `xh` supports multi-word Lich/Sister/Coda weapon names and `ephemera` filtering (e.g., `xh Tenet Arca Plasmor radiation 50`); `wm` accepts suffix-style Chinese Arcane names.
- Fixed Discord button commands failing to execute when AstrBot 4.29.4 acknowledged interactions first.

**Wiki, World State & Cards**

- `wiki` opens the official English Warframe Wiki by default (Simplified Chinese replies can still choose Huiji Wiki in settings or append `灰机`). Unmatched titles fall back to official Wiki search; locations, game modes, and concept pages match more accurately, and crafted part names reverse-lookup relic drops.
- Enriched English info cards with verified descriptions, abilities, mod effects, recipes, and relic drop locations (including Frost and Frost Prime passives).
- Community source and DE-to-community failover now support timed Events, current Varzia offerings, Weekly Clan Rewards, and Simaris targets.
- Updated 1999 Calendar to use **Omni Forma Blueprint**, verified override descriptions, and season names on push notifications; added **Moonflesh Locus Detected** alert label; prioritized Simplified Chinese news headlines when provided upstream.
- Standardized Tenet shop currency to **Corrupted Holokey**, added English Tenet/Coda notes, and assigned distinct colors to English `Cold` progenitor bonuses and cycle states.

**Damage Calculation**

- Added Incarnon normal-attack calculation for *Innodem*, *Praedos*, and *Thalys*, including +40% attack speed and +3 m range note.

**Subscriptions, Group Admin & Admin Panel**

- Subscriptions (`subscribe` / `蹲`) now parse, display, and trigger in the configured **Display time zone** (`Settings → Output → Display time zone`). **After upgrading, existing subscriptions evaluate their saved weekdays and hours in the current display time zone—if that differs from UTC+08:00, trigger times shift accordingly.**
- Group admins can manage per-group commands with `.disablecmd`, `.enablecmd`, `.disabled`, and custom aliases with `.alias`, and configure daily digests with `.digest on 08:00` (using an independent `digest_timezone`).
- All 9 admin panel pages now support both Simplified Chinese and English, with first-run language setup and independent UI vs. card language settings; Appearance previews follow the saved card language and add slot highlighting and low-contrast warnings.
- Added **Command stats** showing 7-day and 30-day call counts, outcomes, failure rates, and approximate P50/P95 handler latency (aggregated by UTC date).
- Fixed narrow-screen control overflow, rapid-save checkbox drops, retry handling after load failures, preview fallback on errors, and freshness table updates during chained actions.

## v1.3.1

**International English Mode**

- Append `-en` for English replies or `-cn` for Simplified Chinese; group admins can set chat defaults with `.language en` / `.language cn` / `.language default`, and dashboard admins can set the global default language.
- English mode uses official DE English names for nodes, missions, items, weapons, factions, and bounty pools (such as *Gladiator Aegis*), with English cards, notices, and push alerts.
- Added English command aliases (`fissures`, `sortie`, `baro`, `arbitration`, `damage`, `subscribe`, `wfhelp`, etc.) and English market/Riven modifiers (`buy`, `max`, `radiant`, `offline`, `madurai`, `neg`).
- Damage calculator recognizes `heavy attack` or trailing `heavy`; fixed English weapon name *Ruvox* in hints.
- Subscriptions lock in their display language at creation time (legacy subscriptions default to Chinese).
- Riven screenshot recognition supports English game clients across both local OCR and vision models.

**Command Menus**

- Automatically registers 19 menu commands on Telegram and Discord when supported by AstrBot.
- QQ Official Bot admins can send `.menu` (`.菜单`) to print the platform command panel list.

**World State & Data Sources**

- Completed community-source card support for Alerts, Invasions, Darvo Deals, Duviri & Zariman cycles, Conclave, Market Discounts, Descendia, and Deep/Temporal Archimedea, matching official DE formatting across direct and fallback modes.
- Admin panel **Maintenance → Connectivity → World state** now probes the active configured sources, warns if config changes require reload, and explains skipped private URLs.

**Rivens**

- Renamed Chinese display label for Projectile Speed to match in-game terminology while keeping old input aliases; fixed physical damage stat ranges on affected weapons and marked unconfirmed stats with `?`.

**Display & Documentation**

- Timestamps across replies, cards, pushes, and the admin panel now follow the AstrBot host system time zone by default (configurable to a fixed UTC offset).
- Removed global Markdown stripping that affected replies from other plugins.
- Added bilingual Simplified Chinese and English README documentation with localized card galleries.

**Fixes for v1.3.0**

- Fixed unranked Riven faction-damage stats being miscalculated by orders of magnitude with inverted signs.
- Fixed 1999 Calendar showing `?` for all entries when using the community data source.

## v1.3.0

**Admin Panel**

- Added connectivity tests on the **Maintenance** page for World State, Community Data, Wiki source pages, and warframe.market, showing per-route status and latency, distinguishing skipped vs. failed checks, and caching results for 30 seconds.
- Optimized panel rendering to skip redundant DOM redraws when data is unchanged, preserving unsaved settings drafts and focus; fixed auto-refresh stopping after visiting the Appearance page.
- Refreshing community snapshots or refetching from source now immediately updates route status, refresh records, and attention items; added a Reload button to the Data page.
- Added a filter box on the Subscriptions page when more than 3 chats have subscriptions; synced the Settings page when resetting the community data URL to default.
- Restored 1-second updates for "Last poll" and paused font progress polling while the browser tab is hidden.
- Fixed font polling interfering with font selection, stale responses overwriting newer state, and earlier Appearance preview failures overwriting newer previews.

## v1.2.9

**Vision & Local Riven OCR**

- Added one-step mode switching on the **Vision** page between Local OCR, Single-model, and Dual-model Riven reading, validating configuration and displaying the verified active mode.
- Added **Single-model** Riven reading mode (disabled by default): uses only the primary Riven provider with progressive enhanced/positional retries while still prioritizing Local OCR when enabled.
- Added a dedicated **Vision** page in the admin panel separating Riven reading and Build scan channels, status, and presets (with an Advanced toggle for legacy compatibility and diagnostics); merged Dependencies and Connectivity into **Maintenance**.
- Added per-provider/per-task custom vision prompt drafts with explicit enable/reset confirmation and side-by-side same-image comparison (one call per candidate after confirmation).
- Added previewable, opt-in **Channel isolation** migration so Riven reading and Build scan can use strictly separate vision providers (with preview and rollback, never auto-migrated on upgrade).
- Added optional dedicated **Equipment text** channel for Build scan and **Disagreement recheck** channel for Riven reading.
- Improved Riven weapon name extraction (separating Latin Riven suffixes) and mod rank verification combining drain color and rank pips.
- Added opt-in **Local Riven OCR** (disabled by default) with panel-assisted setup or custom external path configuration (`Save → Check → Enable`) and single-image test recognition (third-party engines and models are not bundled).

**Dynamic Data**

- Tenet/Coda progenitor bonuses and Acrithis weekly wares are no longer shipped with stale rotating numbers inside the plugin package; they are fetched and cached at runtime on first start with clear expiry indicators and preserved across upgrades.
- Expanded Chinese location names in drop and acquisition tables.

**Market & Rankings**

- Unified warframe.market rate-limit budgeting across `wm`, `wr`, `xh`, trends, ducats, Riven price references, and ranking crawls (with stricter auction quotas, up to ~15 s queueing when busy, and honoring upstream Retry-After intervals).
- Limited Riven analysis price reference to a single request without automatic retry on failure; restricted `rank refresh` to admins while allowing anyone to check `rank progress`.
- Added 30-minute and 10-minute cooldowns for price ranking and live Riven price refreshes respectively, with clear panel notices during cooldown.

**Multi-Platform & Data Improvements**

- Separated vision provider selectors for Riven screenshots, narrow stat reading, and Build scan; improved Build scan coverage for Stances, Exilus slots, and Arcanes with conflict flags.
- Improved mobile layout for Subscriptions, tables-as-cards on small screens, platform-aware Settings, safe defaults for zero/invalid numeric settings, and QQ Official Bot `@` notifications for subscriptions.
- Added QQ Markdown card support for Arbitration, Coda, Steel Path, Damage, and Help cards; added combined image+button messages on QQ Official Bot; added smart line-preserving text splitting for Telegram, Discord, Slack, and KOOK.
- Standardized `-1` to mean page 1 (use `-w` to force plain text); added interactive help, query, pagination, and market whisper buttons on supported platforms.
- Added a separate **Gold tier** theme color; added direct HTTP rotation fetching before FlareSolverr and GitHub API fallback for community snapshots; added automatic community failover with freshness checks when official DE worldstate is unreachable.

## v1.2.8

**Damage Calculation**

- Fixed *Rifle Elementalist* and *Shotgun Elementalist* erroneously adding +90% base damage (inflating direct hits by ~1.9×); their status damage bonus continues working as intended.
- Scoped *Sacrificial Pressure* and *Sacrificial Steel* +33% faction bonus to Sentients only.
- Fixed *Amalgam Furax Body Count* not adding melee attack speed (its bonus is secondary fire rate) and *Gilded Truth* / magazine flat bonuses not being treated as percentage bonuses.
- Enforced single-choice-per-tier for Incarnon evolutions; clarified Elementalist card descriptions and punch-through annotations.

**Coda Progenitor Bonuses**

- Updated bundled Coda weapon progenitor bonuses for the 2026-10-27 Batch B rotation.

**Privacy**

- Masked raw group IDs across push failure logs and admin panel pause reasons (including IDs embedded in upstream adapter errors).

**Other**

- Updated README data source disclosures (noting the unified 1.2 Riven disposition since 2026-10) and included MIT license notices for `warframe-items` and `warframe-public-export-plus`.

## v1.2.7

**Damage Calculation: New Weapons & Enemies**

- Added 23 weapons including *Daikyu Prime*, *Afentis Prime*, *Sporothrix Prime*, *Vadarya Prime*, *Amprex Prime*, *Athodai Prime*, *Kompressa Prime*, *Kuva Ghoulsaw*, *Coda Bubonico*, *Tenet Quanta*, *Thalys*, and more; cleaned up Archgun and Sentinel weapon stats (corrected *Deconstructor* / *Deconstructor Prime* to pure Impact).
- Corrected base stats for 19 common enemies against the English Wiki (Eidolon Teralyst, Profit-Taker, Nox, Crewman, MOA, Leech Osprey, Demolisher, Bombard, etc.) and fixed headshot/critical-headshot multipliers (including *Ignis*, *Ignis Wraith*, *Cyanex*, and Techrot weak points).

**Damage Calculation: Attack Modes & Fire Rate**

- Rebuilt multi-segment attacks, Incarnon forms, Condition Overload (CO) buckets, and Archgun atmosphere/space stats from the English Wiki (fixing multishot on AoE segments, multiplicative CO on Sentinel weapons/*Zakti*/*Kuva Ayanga*, *Angstrum* rockets, *Tenet Plinx*/*Tenet Diplos*/*Athodai* alt-fires, *Lenz* cold bursts, *Proboscis Cernos*, *Mutalist Cernos*, *Ballistica Prime*, *Nataruk* perfect vs. full charge, *Cinta*, and more).
- Unified alt-fire and charge keywords, separated headshot-only explosions (*Vectis* Incarnon, *Zymos*), added spool-up fire-rate modeling for 14 spool weapons (*Soma*, *Gorgon*, *Tenora*, etc.), and modeled *Phenmor* Incarnon fire-rate decay.

**Damage Calculation: Mods, Incarnon Evolutions & Valence**

- Corrected mod ranks, drains, and conditional triggers (*Ambush Optics*, *Aero Agility*, *Pressure Point*, *Brain Storm*, *Skull Shots*, etc.); added 37 mod mutual-exclusion groups; applied conditional stacks for Galvanized/stacked mods when requested.
- Rebuilt Incarnon evolutions (including 20+ melee Incarnons and fixed *MK1* variants), counting only unconditional stat bonuses and annotating conditional perks.
- Expanded Kuva/Tenet/Coda valence bonus support to 51 weapons; misspelled weapon names now report an explicit not-found error instead of silently matching another weapon.

**Rivens, Build Scan, Market & Security**

- Regenerated **Riven stat ranges** (`rivenranges`) from official DE rules and market surveys (excluding ineligible stats for Sentinel/Tome/hitscan/low-IPS weapons, marking unobserved stats with `?`, adding 9 melee Spliced stats, and removing negative base damage on melee).
- Standardized **Riven splice** names and fixed *Parry Angle* scaling (was 10× too small); relaxed faction-multiplier precision rounding in Riven grading.
- Added fallback title-bar weapon re-read in Build scan; filtered low-volume (<3 sales in 48 h) items out of price rankings; aligned trend percentage math; improved warframe.market timeout/rate-limit notices.
- Restricted vision screenshots strictly to the configured provider, disabled failed-scan image retention by default, masked group IDs in logs, and blocked private/loopback URLs unless `allow_private_urls` is enabled.
- Added the **About** page to the admin panel; migrated damage and Riven pool data generation entirely to official DE exports, `warframe-public-export-plus` (MIT), and English Wiki (CC BY-NC-SA), including full SIL OFL 1.1 license text for bundled fonts.

## v1.2.6

**Rivens: New `splice` Command**

- Added **Riven Splice** (`splice` / `紫卡融合`): lists all 18 Riven Splicer combined traits and their 22 source pairs across Universal, Gun, and Melee categories, filterable by weapon name, weapon class, or stat name, with fusion rules in the footer.

**Riven Rankings & Analysis**

- Restored official DE weekly Riven trade reports as the primary **Riven ranking** view; admins can manually trigger a live warframe.market price comparison snapshot (`WM listings / change`) after major updates.
- Added support for unchosen `???` placeholder lines during Riven splicing in Riven analysis; fixed multi-line wrapped stat parsing (such as *Magazine Reloaded/s when Holstered*).
- Added shorthand `2+1` / `3+1` combinations and color-coded column styling in **Riven stat ranges**.
- Added one-click **Fetch live Riven prices** and **Fetch price rankings** buttons on the admin panel Data page, and stabilized automatic price-ranking refreshes to every ~2 days without overlapping runs.

## v1.2.5

**Rivens: Update 44.1.3 Unified 1.2 Disposition**

- Adapted to DE Hotfix 44.1.3 removing per-weapon Riven dispositions (all Rivens unified to 1.2): **Disposition** now displays unified 1.2 alongside each weapon's pre-change disposition and scaling factor, and **Riven analysis** detects legacy pre-change screenshots.
- Added **Riven stat ranges** (`rivenranges` / `词条范围`) displaying Positive, Spliced, and Negative max-rank ranges side by side across `3+1-`, `3+`, `2+1-`, and `2+` combinations, filtered to stats rollable on the weapon.
- Added **Veiled Riven** lookups in `wr` / `wm` (across all 8 categories); fixed shotgun-pistol base stat pools (*Pyrana*, *Detron*, *Bronco*) and 51 variant categories; added auto-correction for 1-character OCR weapon typos and mixed-language faction stat inputs.

**Trends, Arbitrations & Wiki**

- Upgraded **Price trend** (`trend`) to true line charts showing 48-hour and 90-day high/low/latest prices with timestamps.
- Added community median Vitus Essence/hour numbers to **Arbitration** and **Arbitration schedule**, plus a "Next efficient (S/A+/A)" indicator.
- Localized drop locations in Wiki cards, updated disposition labels to unified 1.2, and merged internal code-name duplicates.
- Handed `/help` cleanly back to AstrBot's built-in help and reported partial DE worldstate parse errors explicitly.

## v1.2.4

**Subscriptions & Rotation Data**

- Added hit-count limits to subscriptions (`subscribe` / `蹲`, e.g., auto-cancel after N alerts, combinable with duration limits) and displayed remaining hits in `.status`.
- Added stale-wiki detection for Tenet, Coda, and Acrithis rotations (checking both previous-rotation value matches and Wiki last-modified timestamps) so un-updated pages are never locked in as fresh.
- Added **Refetch from source** on the admin panel Data page and chat refresh commands (`tenet refresh`, `coda refresh`, `acrithis refresh`) with per-item cooldowns and hourly rate limits.
- Added optional WFHelper fallback setting for progenitor bonuses; separated same-name PvE vs. PvP items (e.g., *Balla*) and cleaned raw Wiki card data.

## v1.2.3

**Wiki Cards, Admin Panel & Stability**

- Fixed Zaw part Wiki cards showing zeroed/garbled weapon stats and trimmed floating-point tails in mod descriptions; prioritized exact item and game-mode pages (`wiki Balla`, `wiki Arbitration`).
- Added clear error diagnostics and a **Reset to default URL** button when a custom community data URL fails; marked runtime-fetched Riven dispositions cleanly in the data registry.
- Stopped background warmup tasks before closing HTTP clients on plugin reload to prevent `client has been closed` log noise.

## v1.2.2

**Subscriptions, Rankings & Admin Panel**

- Instead of immediately deleting a group's subscriptions after temporary delivery failures, the daemon now **pauses** push for that group, retries every 6 hours, and only cleans up after 7 days (still cleaning up immediately if kicked or disbanded); groups can resume via `.enable push` or the admin panel.
- Price-ranking refreshes now require ≥80% item coverage before advancing the timestamp and prioritize missed items on the next pass; sped up domestic fallback mirror switching for community snapshots.
- Added **Community snapshot routes**, **Data registry**, **Active data ledger**, and paused-group management to the admin panel.

## v1.2.1

**New Admin Panel**

- Launched the **SDJKBOT Operations** plugin page in the AstrBot dashboard (AstrBot ≥ 4.24.1, admin-only): data freshness, masked subscription overview, push daemon status, one-click community snapshot refresh, FlareSolverr/vision connectivity checks, and full **Appearance** customization (colors, 4 presets, live preview, backgrounds, logos, and custom font upload/URL import).

**Riven Market, Damage & Baro / Arbitration**

- Improved `wr` stat aliases (`CC`/`CD`/`MS`/`SC`, case-insensitive English stats, strict `3+1` matching without silent relaxation, and fixed weapon names containing `&`).
- Added theoretical-estimate disclaimer to damage cards; fixed *Arbucep* ammo consumption, Steel Path ×2.5 enemy HP/Shield scaling, and *Split Flight* exclusions.
- Grouped Baro Ki'Teer offerings by category with color tags and aligned columns; marked low-sample (<5 runs) Arbitration ratings with `*`; enabled community snapshot updates for Arbitrations, Baro history, and Riven dispositions; switched marketplace category to Entertainment.

## v1.2.0

**Complete Card Redesign**

- Redesigned all image cards (keeping the Orokin gold-on-dark aesthetic) with top-line summaries, aligned zebra-striped tables, unified footers, dedicated warning boxes, better mobile readability, and ~2× faster rendering.
- Reorganized Help, Market (`wm`/`wr`/trends), Damage, Riven analysis, and Fissure cards; fixed `∞` auction icons, decimal price coloring, and ephemera `★` markers.

**World State, Subscriptions, Relics & Arbitrations**

- Fixed Timers, Archon Hunt localized names and levels (130–150), Baro next-visit predictions, Bounty pools, Infested Invasion progress, Railjack fissure mission types, 14-day Arbitration schedules, Nightwave Elite tags, and Prime Vault/Varzia bundles; unified error cards.
- Improved subscription push behavior: no backlog flood on new subscriptions, time-window-scoped `@` mentions, `.disable push` pausing without deleting subscriptions, 30-minute restart catch-up, and space=AND / comma=OR fissure filter semantics.
- Added vaulted relics to `primevault`, Ducat gold/silver/bronze coloring on relic parts, event/Baro acquisition sources, and rebuilt the relic/drop index from official drop tables.
- Refreshed Arbitration community tiers (lowering F-tier threshold to <450 Vitus/hr), localized new Alert reward names, fixed Coda batch display, and added `vision_provider_id_line` for narrow Riven stat reading.

## v1.1.9

**Build Scan & Damage Calculation**

- Fixed `scandamage` parameter parsing (`level`, `headshot`, `heavy`, `status` stacks) so it matches `damage`; included fire-rate mods and post-mod `▸` panel values in Build scan; added auto-correction for swapped Impact/Puncture/Slash rows.
- Applied matching elemental mod bonuses to Heat/Toxin/Electricity DoTs; updated humanoid headshot multiplier to ×3; implemented per-weapon Condition Overload buckets (direct hits only, no longer inflating DoTs or AoE); corrected *Weeping Wounds* formula.
- Switched Incarnon weapons to default to Base Form (add `incarnon` to switch), calculated Incarnon sustained DPS from charge pools, removed double-counted attack segments, fixed 9 AoE weapon crashes (*Komorex*, *Trumna Prime*, *Grattler*, *Kuva Ayanga*, *Mausolon*, etc.), activated stacked fire-rate mods, and calibrated *Epitaph* / *Epitaph Prime* full-charge cadence from frame-by-frame testing.

## v1.1.8

**Riven Splicer Labels & `wr` Auction Improvements**

- Shortened display labels for the 18 Riven Splicer stats while supporting full, medium, and short aliases.
- Included offline listings by default in `wr` (sorted after online listings) alongside listing ages (`s`/`m`/`h`/`>100h`), non-buyout bid listings (`∞`), explicit empty-result messages, and traceable pool logs.

## v1.1.7

**Update 44 Riven Splicer & Market Updates**

- Added full support for all 18 Update 44 Riven Splicer stats across Riven grading and `wr` market search (fixing misbindings with base elements/crit damage/ammo max), prioritized manual weapon names with 1-character typo fallback, removed multi-provider racing, and added Shotgun Zoom base stats (44.0.2).
- Expanded `wm` part keywords (+8) and `wr` stat mappings (32 → 50); refreshed rotation and Acrithis snapshots.

## v1.1.6

**Riven & Build Scan Vision Accuracy**

- Fixed parenthetical multipliers (such as `2x for Heavy Attacks`) hijacking Riven stat values; trimmed narrow-read and scan prompts to remove literal example numbers that caused hallucinated stats; improved JSON recovery; fixed 4 Incarnon reverse-calculation edge cases.

## v1.1.5

**Community Arbitration Ratings & Drop Table Rebuild**

- Integrated community-measured `arbi.wf.wiki` leaderboard medians (9,000+ runs) keyed by canonical node IDs (`SolNodeXXX`), raising rating coverage from 16/88 to 64/88 with sample counts and team-skill footnotes.
- Rebuilt drop tables with mode-aware keys (`planet · node · mode · rotation`, 4,148 → 5,570 entries), fixing mislinked fallback cards and Railjack cache collisions, and added Cryotic Front excavation tables.

## v1.1.4

**Riven Families, 9 New Subscriptions, Translation & Alerts**

- Switched Riven family detection to official DE `parentName` lineages, unified Kitgun dual-mode pistol base stats, fixed recoil sign inversion and multiplier parsing, and repaired automatic price-ranking refreshes.
- Added 9 subscribable events (Bounties, Steel Path Honors, Riven Slivers + new `slivers` command, Incarnon, Tenet, Coda, Varzia, 1999 Calendar, Nightwave), `T1–T6` fissure tier aliases, and initiator `@` mentions on QQ.
- Added the `translate` command, NFKC name normalization, localized Alert rewards (1,386 StoreItems), weapon acquisition sources in knowledge base entries, and missing glyphs in the bundled font subset (53 → 55 main commands).

## v1.1.3

**Market Fixes, Faster Startup & Community Contributions (PR #2 @AoaoMH)**

- Fixed `wr` multi-stat AND filtering, `any negative` filtering, price bounds, and online-first sorting; fixed Riven multiplier-line parsing and exact official weapon matching; moved 2.5 MB market table loading to background warmup; fixed multi-word Arbitration node column shifts; expanded bounty/slang aliases, redesigned bounty cards, and auto-derived full version numbers in card watermarks.

## v1.1.2

**1999 Calendar Redesign & Official Sanctum Names**

- Redesigned `calendar` into a single full-season card with dated To-Do, Prize, and Override blocks; updated Descendia checkpoint floors 7/14/21 to official Sanctum names and added localized Riven reward labels.

## v1.1.1

**Official Localization & Rich-Text Cleanup**

- Replaced 112 residual English Warframe ability names and 433 mod/augment descriptions with official Simplified Chinese strings, aligned 12 hotfix keys (*Alad V*, *Entrati Coin*, Archimedea modifiers), and stripped 92 raw rich-text tags from card output.

## v1.1.0

**Snapshot & Official Hotfix Alignment**

- Refreshed bundled progenitor bonus and Acrithis snapshots, aligned 12 official hotfix localization keys, and reiterated the plugin ID migration to `astrbot_plugin_warframe_sdjkbot`.

## v1.0.9

**Official Chinese Coverage, Layout Polish & Plugin ID Migration**

- Removed the chat-assistant command (54 → 53 main commands).
- Expanded bundled official Chinese keys to cover `CircleOfHell` (Descendia), `1999` (Höllvania Calendar), `Narmer`, and `Weapons`; fixed 5 Descendia mission-type mappings and filtered `[PH]`/`|val|` placeholders.
- Improved card alignment across Bounties, Fissures, Void Storms, Arbitration schedules, and Simaris targets; improved rendering performance by ~10%.
- Fixed Riven polarity-line filtering, Vandal/Wraith family variants, relic package-import crash, duplicate push daemons across reloads, Venus Deepmine Steel Path rewards, and runtime-first progenitor bonus loading.
- Migrated plugin ID from `astrbot_plugin_warframe` to `astrbot_plugin_warframe_sdjkbot` (see AstrBot#10198).

## v1.0.8

**Persistent User Fonts, Community Snapshots & `wm` Filter Fixes**

- Automatically migrated custom user fonts to `data/plugin_data/.../fonts/` so they survive plugin updates; added tiered FlareSolverr warning levels and `bot-data` community snapshot fallback (aligned to `XX:05 UTC` with 30-minute light polling when FlareSolverr is unavailable).
- Fixed `wm` max-rank, relic refinement, and Foil/Atragraph mod filters; expanded Warframe slang/nickname Wiki lookups and added KB document #14.

## v1.0.7

**Bundled Font Subset, Wiki Cards & FlareSolverr Self-Healing**

- Bundled a Noto Sans CJK SC font subset (6,763 GB2312 characters + symbols) and full Wiki intro/mod-effect databases directly in the marketplace/open-source package for out-of-the-box image rendering.
- Rebuilt crashed FlareSolverr Chromium sessions via `destroy → create`, raised `maxTimeout` to 120 s, recycled sessions before each refresh cycle, and updated Coda Batch B bonuses.

## v1.0.6

**Weapon Variants, Wiki Dispositions & Cetus Tent Bounties**

- Added Plains of Eidolon small-tent bounties (A/B/C), clickable Wiki text links paired with intro cards, material/recipe/decoration cards, 1,997 translated mod descriptions, and Chinese shorthand relic lookups (including *Citrine Prime* and updated drop tables).
- Added weapon variant parsing across `dispo`, `wr`, `xh`, and `damage`, switched Riven dispositions to the official Wiki table (418 → 649 entries), and fixed 9 player-reported Riven bugs.

## v1.0.5

**Maintenance Release**

- Internal maintenance update with no user-visible changes.

## v1.0.4

**Faster Build Scan, Pip-Based Mod Rank Detection & Automated Acrithis**

- Auto-downscaled oversized build screenshots to ≤1600 px before sending to vision models (~2× faster), introduced local rank-pip + max-rank-line verification across 1080p/1440p/4K and light/dark UI themes, classified Riven mods separately, and guarded against missed mod rows.
- Fixed Coda progenitor parsing for `Dual ` weapon prefixes, rendered bare `subscribe` help as a card, and automated weekly Acrithis offerings refreshes.

## v1.0.3

**Push Reliability, Command Yielding, `wm` Matching & Rebrand**

- Fixed broken Arbitration and Steel Path Invasion push subscriptions, enabled non-fissure subscription filters, and removed retired Alert subscriptions.
- Rebranded display name to **Warframe SDJKBOT** (no reinstall required); yielded `/` commands occupied by built-in or other plugins; prioritized official names over slang in `wm` and fixed Primed mod matching; fixed Tenet/Coda auto-refresh stalls and Acrithis Monday 00:00 UTC reset cadence.

## v1.0.2

- Initial AstrBot plugin marketplace release (`skyti1437/astrbot_plugin_warframe`).
- Stored all user data and runtime snapshots under `data/plugin_data/<plugin_name>/` with one-time legacy migration.

## v1.0.1

- Fixed `wm` part keyword filtering so single-part blueprint queries no longer return full sets; added missing official Simplified Chinese item names.

## v1.0.0

- Reset versioning to `1.0.0` with unified branding.
- Reworked Kuva/Tenet/Coda weapon auction search, added Baro Ki'Teer next-visit predictions, fixed admin commands, and completed a security hardening pass.
