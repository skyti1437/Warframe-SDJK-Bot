# Warframe SDJKBOT · 奥罗金 v1.6.2

**简体中文** · [English](https://github.com/skyti1437/Warframe-SDJK-Bot/blob/main/README.en.md) · [更新日志](https://github.com/skyti1437/Warframe-SDJK-Bot/blob/main/CHANGELOG.md) · [反馈问题](https://github.com/skyti1437/Warframe-SDJK-Bot/issues) · [项目仓库](#版本选择与项目仓库) · [安装](#安装与升级)

**面向 Warframe 国际服玩家的 AstrBot 聊天助手。** 在 QQ、Telegram、Discord 等平台查裂隙、仲裁和周常轮换，找遗物和部件，比较市场价格。还可以分析紫卡、识别配卡截图、计算伤害，或订阅感兴趣的任务。

**经典版**默认使用奥罗金卡片和经典运维面板。在 WebChat 里可以筛选裂隙、订阅任务、对比两套配装。

共 **66 个主指令**。先发 `帮助` 或 `wfhelp`，查看当前会话可用的指令。

## 聊天效果

以下卡片由本版插件使用模拟数据生成，价格、倒计时、卖家名和伤害数值仅供演示。

| 钢铁之路裂隙 · `裂隙 钢铁` | 遗物奖励 · `遗物 前纪 A1` |
| --- | --- |
| ![按纪元查看任务、节点、派系和剩余时间](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/fissures-zh.png) | ![前纪 A1 的奖励稀有度、杜卡德与参考价](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/relic-zh.png) |

## 经典运维面板

在 AstrBot「扩展功能」打开「SDJKBOT 运维面板」。从左侧查看指令调用量和耗时，管理开关、订阅与外观。面板截图使用模拟数据。

![奥罗金面板的指令调用量、成功次数和响应耗时](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/console-zh.png)

在「指令开关」里按需启用功能，在「外观」用样卡核对配色后再保存。

| 指令开关 · 按用途启用 | 外观 · 预览奥罗金卡片 |
| --- | --- |
| ![在指令开关中按用途管理可用命令](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/controls-zh.png) | ![在经典面板修改奥罗金主题并预览聊天卡片](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/appearance-zh.png) |

## 版本选择与项目仓库

**两款插件共用指令，在同一个 AstrBot 实例里选一款启用。** 想保留原来的运维面板，只换聊天图片，可以直接装皮肤。

| 仓库 | 什么时候需要 |
| --- | --- |
| [经典版 · 奥罗金](https://github.com/skyti1437/Warframe-SDJK-Bot) · [下载插件](https://github.com/skyti1437/Warframe-SDJK-Bot/releases) | 沿用原插件和订阅，使用奥罗金卡片、经典运维面板、裂隙筛选与配卡对比 |
| [虚空版](https://github.com/skyti1437/Warframe-SDJK-Void) · [下载插件](https://github.com/skyti1437/Warframe-SDJK-Void/releases) | 使用虚空控制台，在 WebChat 筛选卖家、试算配装、规划遗物远征和管理个人进度 |
| [语言、字体与 Wiki 资料](https://github.com/skyti1437/Warframe-SDJK-Assets) · [下载资源](https://github.com/skyti1437/Warframe-SDJK-Assets/releases) | 简中和英文已内置。需要繁中、增强字体或 Wiki 长文时，按面板提示选择资源包 |
| [卡片皮肤与界面工坊](https://github.com/skyti1437/Warframe-SDJK-Skins) | 下载星图、虚空、分色皮肤，或跟随教程制作卡片、交互视图和面板。虚空版已内置这三套皮肤 |
| [独立伤害引擎](https://github.com/skyti1437/warframe-damage-engine) | 两版可连接同一套服务，用于伤害计算、配卡和词条推荐。查裂隙、遗物和市场无需安装引擎 |

## 常用指令

| 想查什么 | 可以直接发送 | 回复里有什么 |
| --- | --- | --- |
| 世界时效与任务 | `时效`、`裂隙 钢铁`、`仲裁`、`突击` | 开放世界昼夜、裂隙纪元与派系、仲裁评级、剩余时间 |
| 周常与商店 | `本周灵化`、`奸商`、`钢精`、`娜塔喀萨` | 轮换武器、商人到访、可兑换物品和所需材料 |
| 遗物与掉落 | `遗物 前纪 A1`、`部件 Wisp Prime 系统`、`掉落 重锤射击` | 看一颗遗物能开什么，反查部件来自哪颗遗物，查 MOD 获取地点 |
| 组队刷取 | `远征 伏特P 4人 2轮 200光体`、`金垃圾` | 按目标、人数与光体预算排开核桃顺序，比较杜卡德价值 |
| 市场与拍卖 | `wm 膛线`、`趋势 膛线`、`wr 绝路`、`xh 赤毒海克` | 在售单、成交走势、紫卡和玄骸武器拍卖 |
| 紫卡与配装 | `倾向 绝路Prime`、`词条范围 绝路Prime 3+1-`、`伤害 卡拉克`、`配卡推荐 凤殁` | 查倾向和词条范围，计算武器伤害，对比配装 |
| 截图识别 | 随配卡截图发 `识卡`，核对后发 `识卡伤害` | 逐槽检查识别的 MOD 和等级，再按这套配装计算伤害 |
| 个人进度 | `清单`、`缺件 伏特P`、`精通 伏特P`、`今日 40分钟` | 记录完成情况、缺件和精通，按可用时间安排任务 |
| 百科与翻译 | `wiki 膛线`、`翻译 膛线` | 查 Wiki 条目、核对中英文物品名 |
| 订阅提醒 | `蹲 帮助`、`蹲 裂隙 钢铁 生存 1小时` | 在允许主动推送的会话中，等指定任务出现时提醒 |

伤害计算、配卡推荐和词条推荐需要管理员接入独立引擎。识卡还要配置图片识别。可用指令和推送权限取决于管理员设置与聊天平台。

若群里要求唤醒机器人，先 @ 它。QQ 官方群的帮助按钮会把指令填入输入框，确认发送后才执行。

消息末尾加 `-w` 看文字、`-t` 看图片、`-2` 翻到第 2 页。`裂隙 -en` 只改变本次回复。`fissures -cn` 仍会用简中回答。输入和回复可以使用不同语言。

## 市场查价与成交走势

买之前，先看在线卖家的在售单，再对照最近的成交中位价和成交量。挂单价可能与成交价不同。

| 市场在售单 · `wm 膛线` | 成交走势 · `趋势 膛线` |
| --- | --- |
| ![膛线的在售价格、数量和卖家在线状态](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/wm-zh.png) | ![膛线的成交中位价和成交量](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/trend-zh.png) |

## 任务查询、紫卡与配装

| 世界时效 · `时效` | 当前仲裁 · `仲裁` |
| --- | --- |
| ![开放世界昼夜和日常、周常倒计时](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/timers-zh.png) | ![当前节点、任务类型、评级与下一场预告](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/arbitration-zh.png) |

想核对词条，可以发 `紫卡分析 绝路Prime 暴击225 暴伤178 负变焦36`。想看自己的配装伤害，随截图发 `识卡`，确认各槽位后，在同一会话发 `识卡伤害`。

| 紫卡分析 · `紫卡分析` | 配卡识别与伤害 · `识卡 → 识卡伤害` |
| --- | --- |
| ![绝路 Prime 的暴击、暴伤与负变焦词条在各自区间中的位置](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/analysis-zh.png) | ![卡拉克配装的靶标条件、膛线等级和 30 秒平均伤害输出](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/scandamage-zh.png) |

## 作战计划与周商店

| 今晚只有 40 分钟 | 这周值不值得换 |
| --- | --- |
| ![40 分钟作战计划，按次序列出任务和预计耗时](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/session-zh.png) | ![娜塔喀萨货单，每一行列出商品份数和所需材料](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/weekly-zh.png) |
| 发 `今日 40分钟`，按时间排好先后顺序。 | 发 `娜塔喀萨`，先核对更新时间，再看每份材料。 |

计划图使用模拟进度。商店图取自 2026 年 12 月 28 日的社区记录，实际货单请以游戏内为准。

**计划只读你的记录。** 可用时间为 5～180 分钟，耗时是估算值，完成后需自行勾选。群里默认只给公共建议。发 `今日 30分钟 我的 缺件` 会向当前会话展示所选目标和缺件。想保密可转私聊，私聊加 `公共` 可排除个人记录。插件不读取游戏账号或库存。

## 在 WebChat 里继续操作

查 `裂隙` 后，打开「裂隙与蹲点」筛选任务，确认条件后再订阅。已配置引擎时，可从「伤害」或「识卡伤害」结果打开「配卡对比」，用相同靶标比较两套方案。没有交互视图的聊天平台仍可直接收图或文字。管理员从 AstrBot 的「扩展功能」进入「SDJKBOT 运维面板」。

## 安装与升级

插件代码支持 Python 3.10+。使用 AstrBot 4.x，运维面板需 4.24.1 或更新版本，聊天交互推荐 4.30 系列。可在插件市场查找 **Warframe SDJKBOT**，安装前请核对市场显示的版号。下面的操作适用于 1.6.2。

1. 已有实例先备份插件配置、`data/plugin_data/astrbot_plugin_warframe_sdjkbot/` 和正在用的插件版本。相同指令的插件只启用一款。切换插件时请分开保留各自的数据目录。
2. 在 AstrBot 里安装对应版本的**插件 ZIP**。手动安装时，确认 `metadata.yaml` 位于 `data/plugins/astrbot_plugin_warframe_sdjkbot/` 第一层，在宿主的 Python 环境里执行 `python -m pip install -r requirements.txt`。
3. 重载后发 `wfhelp`，再发 `时效 -w`。先确认消息能往返，再检查「运维面板 → 数据 → 数据来源」的时间。升级前后各试一次自己常用的指令。需要回退时停用插件，恢复原版本和匹配的备份后再启用。

从 1.5.0 升级时沿用原插件标识。默认仍为奥罗金。可选的繁中与百科资源继续按各自版本校验。自动下载默认开启，实际下载取决于启用的功能。新安装的伤害、配卡推荐、词条推荐、识卡和识卡伤害默认关闭。

## 语言、字体与百科长文

简中和英文随插件提供。单条消息的 `-cn`、`-en`、`-tc` 优先于会话语言，之后才看全局设置。管理员可用 `.语言 en` 修改当前会话，`.语言 默认` 恢复跟随全局。面板语言和聊天语言可分开选择。

**繁中图片需要两个包。** 在「维护 → 语言包」安装繁中语言与字体，完成后发 `裂隙 -tc` 试一张图。需要手动选择版本或服务器无法下载时，打开「维护 → 资源包与离线导入」。

![在维护页中选择本地 ZIP 并确认导入](https://raw.githubusercontent.com/skyti1437/Warframe-SDJK-Bot/main/assets/readme/packs-zh.png)

| 用途 | 适配文件 | 下载批次 |
| --- | --- | --- |
| 繁中语言 | `locale-tc-1.1.1.zip` | [assets-v1.2.1](https://github.com/skyti1437/Warframe-SDJK-Assets/releases/tag/assets-v1.2.1) |
| 繁中出图 | `fonts-tc-1.0.0.zip` | [assets-v1.1.0](https://github.com/skyti1437/Warframe-SDJK-Assets/releases/tag/assets-v1.1.0) |
| 中英百科长文 | `wiki-intro-1.0.1.zip` | [assets-v1.2.1](https://github.com/skyti1437/Warframe-SDJK-Assets/releases/tag/assets-v1.2.1) |
| 简中生僻字补全 | `fonts-sc-enhanced-1.0.0.zip` | [assets-v1.0.0](https://github.com/skyti1437/Warframe-SDJK-Assets/releases/tag/assets-v1.0.0) |

选定资源后可直接「在线安装」。离线时从对应批次下载附件，保留原文件名和 ZIP 内容，点「选择离线 ZIP」，校验通过后点「确认导入」。再点「刷新状态」，对照当前版本和目标版本。版本或校验不符时，重新下载面板指定的文件。仓库的源码 ZIP 无法代替资源包。

## 换一种卡片排版

想保留当前面板又换卡片时，可从[卡片皮肤目录](https://github.com/skyti1437/Warframe-SDJK-Skins/tree/main/packs)选择星图 Atlas、虚空 Void 或分色 Prism。只下载所需的皮肤 ZIP。切回默认选项即可恢复奥罗金，指令和订阅不变。

打开「外观 → 卡片皮肤」，先预览「30 条裂隙」检查长表和派系列，再用「时效」检查分区。预览满意后点「应用」。不同版式分开保存配色，背景和右下角氏族角标由本实例共用。长图可从背景下缘取色延伸。

| 拿到什么 | 入口 | 结果 |
| --- | --- | --- |
| 基础皮肤 ZIP | 导入 ZIP | 核对插件清单，装好后再选择应用 |
| 朋友分享的 JSON | 导入样式 | 需先装好相应版式 |
| 朋友分享的样式 ZIP | 导入样式 | 可一起带上已登记的基础皮肤 |

导出样式会排除上传的图片，默认省略署名。下载链接只用一次，90 秒后失效，可重新导出。有人先保存或插件刚重载时，重新打开页面再操作。

## 用界面工坊重做布局

打开「制作 → 从卡片库新建」可按名称和指令搜索，跨组勾选所需卡片。51 条主指令提供专用字段，适用范围取决于当次回复。建议先只选「信条」和「终幕」，调好元素、武器名和加成列，再按需添加其他卡片。新草稿有独立标识。分享前请填写署名和许可。

在「外观 → 界面工坊 v2」打开「教程」，点「打开练习草稿」。试着把裂隙按星区分组，把派系放在节点左边，再切换到 90 条样本检查分页。也可以从「轨道信标」或「象牙档案」开始。制作时只展示模拟内容。

1. 使用「导入 ZIP」载入界面包，或在「制作」里调整布局、字段、明暗色和题图。只分享其中一张卡时，用「只导出部分布局」。个人背景、角标和聊天数据不随包导出。包里附带的题图、作者和许可会一同分享。
2. 点「检查并安装」复核内容和摘要。安装不会启用。在「已安装」中先只选「虚空裂隙」，应用后发 `裂隙 -t` 看图，`裂隙 -w` 看文字。在支持交互的 WebChat 发 `裂隙` 可以继续筛选和确认蹲点。
3. 随时点「撤销上次更改」或「全部恢复原版」。已有皮肤和配色会保留。卸载一个界面包会同时清除这一步撤销记录。同标识更新后要重新指定应用范围。

奥罗金支持裂隙与蹲点、配卡对比。遇到其他版本专有的视图，安装前会列出跳过项。两版都能重排运维首页、导航和数据页。界面包只包含布局声明和静态 PNG，不能添加指令、脚本或授权。请核实作者和图片来源。卡片皮肤、样式和语言资源仍用各自的入口。

## 货单、价格和时间从哪里来

- **世界状态**看「数据 → 数据来源」的最近读取时间和实际使用的通道。时效卡部分栏目为空时，可单独查询对应指令。若本机代理把内置站点解析到 `198.18.0.0/15`，先核实回环 HTTP 代理与 DNS 配置，再考虑 `builtin_proxy_dns`。保留私网访问限制。
- **信条、终幕、言录使和娜塔喀萨**依赖玩家维护。Wiki、WFHelper 和 [bot-data 社区快照](https://github.com/skyti1437/Warframe-SDJK-Bot/tree/bot-data) 可能转述同一份记录。倒计时只指向重置时间。娜塔喀萨每周一 00:00 UTC 划周，发 `娜塔喀萨 刷新` 可复核同周改价。来源未更新时，保留原时间。跨周请留意「上期」或「等待更新」。
- **市场**先看快照时间、卖家状态和物品等级。`-r` 用于复制游戏内密语，联系卖家前请重新确认挂单。
- **配装**需要管理员连接[独立伤害引擎](https://github.com/skyti1437/warframe-damage-engine)。在「伤害引擎」检查已保存的服务，确认协议与数据可用后，再到「指令开关」开启所需功能。更换引擎后重新计算。截图识别还需配置相应读取渠道。

## 管理订阅

QQ 官方机器人和 Webhook 接入都需要群主允许机器人主动发言。若 AstrBot 重启后面板提示等待识别群聊，请在目标 QQ 群 @机器人 发送 `wfhelp`。识别前会保留订阅并暂缓早报。是否送达还取决于平台权限和可用额度。

群管理员可发 `.禁用列表` 核对本群设置。在支持主动发送且已授权的群里先发 `.开启 推送`，再用 `蹲 帮助` 查看条件。`.早报 开启 08:00` 安排每日简报，`.早报 关闭` 停止简报。

「蹲」按「设置 → 输出 → 显示时区」解释星期和小时，修改后下一轮生效。早报单独使用 `digest_timezone`。升级时请核对这两个时区。

## 遇到问题

| 现象 | 先检查 |
| --- | --- |
| 发帮助没有反应 | 群里 @ 机器人后发 `wfhelp`，核对唤醒规则、群禁用列表和指令开关 |
| 有文字，图片或按钮没出现 | 分别试 `裂隙 -w` 和 `裂隙 -t`，核对平台的图片与 Markdown 权限 |
| 语言切换成功，部分字仍是方框 | 在维护页核对所选语言包和字体包各自的版本 |
| 货单刚重置却没变化 | 看货单原时间，等待社区更新。手动刷新也可能得到上一期 |
| 无法导入 ZIP | 核对资源、皮肤、样式三个入口，保留下载时的文件名和内容 |

[反馈问题](https://github.com/skyti1437/Warframe-SDJK-Bot/issues)时，请说明插件和 AstrBot 版本、平台、语言、复现步骤和预期结果。指令里的真实参数请用示例替代。截图和报错片段只保留相关部分，遮住账号、群号、二维码、令牌、私有地址和本机路径。请勿上传完整日志或配置备份。

<details>
<summary>管理员参考 · 指令开关、模型渠道与本地 OCR</summary>

## 配置

在 AstrBot 后台的插件配置页（或运维面板「设置」页）修改。常用的几项：

| 配置项 | 说明 |
| --- | --- |
| `default_language` | 默认显示语言：内置 `cn` 和 `en`。装好繁中包可选 `tc`。会话和单条消息可以覆盖默认值 |
| `display_timezone` | 回复、卡片、推送、运维面板及订阅时间窗的时区。默认跟随 AstrBot 运行环境，可选 `UTC+10:00`、`UTC+05:30` 等固定偏移。保存后，已有订阅的小时和星期从下一轮起按新时区执行。游戏刷新按数据源时刻计算，群早报按 `digest_timezone` 发送 |
| `worldsource` | 世界状态数据源：`de` = DE 官方直连（默认，支持在 `de_worldstate_url` 配置多个镜像按顺序容灾）/ `warframestat` = 社区镜像（已与官方源展示口径对齐） |
| `wiki_link_source` | 默认打开英文 Warframe Wiki，中文回复也可配置为灰机 Wiki。 |
| `damage_engine_portable_port` | 本机引擎端口。在「伤害引擎」保存空闲端口后可下载部署 |
| `damage_engine_url` / `damage_engine_token` | 自定义远程地址与可选 Bearer 令牌。已保存的合法自定义地址用于计算和连通检查 |
| `default_platform` | 默认平台 `pc` / `ps` / `xb` / `sw`（群里可用 `.默认平台` 覆盖） |
| `render_mode` | `image`（默认图片卡片）/ `auto`（长内容才出图）/ `text` |
| `super_admins` | 超级管理员的发送者 ID，不是群管理员也可以用管理指令 |
| `vision_provider_id` | 旧配置兼容主渠道；留空从已添加的视觉渠道自动挑选 |
| `vision_provider_id_riven` | 紫卡专用主读；迁移前留空沿用 `vision_provider_id`，主动迁移确认后留空即停止紫卡识别 |
| `vision_provider_id_line` | 紫卡逐行词条窄读；留空沿用紫卡主读；迁移前指定的渠道不可用时回落紫卡主读，迁移确认后不回落 |
| `vision_provider_id_scan` | 配卡识卡专用；迁移前留空沿用 `vision_provider_id`，主动迁移确认后留空即停止识卡 |
| `vision_provider_id_scan_equipment` | 配卡装备文字（可选）：只读装备区的名称、容量数字与面板文字；留空沿用配卡主读的首个渠道，指定后取不到不回落 |
| `vision_provider_id_line_recheck` | 紫卡分歧复读（可选，留空关闭）：主读完整但与窄读不一致时，最多同图再读一次；复读与主读逐项一致才采用，否则保留待核对结果 |
| `riven_single_ocr` | 紫卡单模型读取（默认关闭）：开启且本地 OCR 未启用时只用紫卡主读渠道读取，见「紫卡读取方式」 |
| `scan_detail_mode` | `auto`：有可用按钮则按需给详情；`lazy`：始终按需；`eager`：始终两页 |
| `flaresolverr_enabled` / `flaresolverr_urls` | FlareSolverr 开关与地址（可选，见下） |
| `community_data_url` | 社区数据地址，留空用本项目公开仓的 bot-data（见下） |
| `push_interval` / `proxy` / `http_timeout` | 推送轮询间隔与网络参数 |

### 视觉模型选型与独立配置

紫卡与配卡识卡可分别配置：两项专用主渠道都显式设置后，调整其中一项不会改变另一条路线；紫卡窄读还可另选渠道。迁移前（兼容模式）仍留空的项按上表回退，因此修改兼容主渠道会影响依赖它的项。运维面板分别在「紫卡分析」和「伤害引擎」配置两类主读渠道；要让两类严格独立，需在「紫卡分析 → 渠道隔离」预览并主动确认迁移（见下文「紫卡与配卡渠道的主动迁移」），升级插件不会自动迁移。
紫卡主读与配卡识卡显式指定后只用所选渠道，取不到时停止本次识别，不改用其它渠道。

- **紫卡**：可在模型渠道里使用通过 API 调用的 OCR 类模型（如官方 Qwen-VL-OCR，与下文的本地 OCR 引擎不同）；已有稳定配置可继续沿用原通道和紫卡提示词。整屏配卡的表现不能替代紫卡验证。模型须按各自输出契约读清中文小字、词条正负号、小数点和百分号，以及卡面首行的官方武器名或模块部件名。模块化武器要读准首行官方腔体/部件中文名；名称后面的拉丁部分是紫卡词缀，不混入武器名；窄读另需遵守逐行词条输出契约。
- **配卡识卡**：需要更强的布局读取，完整覆盖多卡网格、姿态与特殊槽，区分已装卡和库存，并保持面板标签、数字及箭头两列对应。截图左上角的标题可能是玩家自定义的武器名，按原文读取，不根据 MOD 或紫卡名称推测官方武器。视觉模型负责读字，插件反推 MOD 等级并核验面板，伤害详情由独立引擎计算。配卡识卡使用模型渠道。

最低能力以任务契约与实际截图验证为准，不按参数量的 B 数设未经验证的门槛。接入新模型时，先用自己的截图分别验证紫卡与配卡，再选择各自渠道。


### 紫卡读取方式：本地 OCR / 单模型 / 双路模型

紫卡截图有三种读取方式。后台「紫卡分析 → 紫卡识别 → 读取方式」列出三者的说明、已保存的选择和**当前实际生效**的方式；实际生效按后端回读的本地 OCR 状态、已保存设置与路由解析推算，读不到或彼此对不上时显示「待确认」，不把未保存的草稿或旧缓存当作已生效。

| 方式 | 怎么读 | 适合 | 需要 |
| --- | --- | --- | --- |
| 本地 OCR | 插件所在机器上的本地 OCR 引擎读武器名和词条，截图不交给模型渠道 | 不想把紫卡截图发给模型服务商，或不想占用模型额度 | 在「本地紫卡 OCR」部署或检查已有环境，再点「启用本地紫卡 OCR」 |
| 单模型 | 只用紫卡主读渠道：先读原图，核对未通过时同一渠道再读增强图，仍有疑问再按位置复读；最多三份读取视图，首读通过即停止 | 有一个擅长读文字、兼容图片对话接口的模型渠道，想少配几个渠道 | 开启 `riven_single_ocr`，本地 OCR 未启用，并在 `vision_provider_id_riven` 明确选择渠道 |
| 双路模型 | 主读读整张卡，词条窄读逐行抄词条，两路对齐核对；可选分歧复读 | 沿用原有配置，或想给两步分别选模型（也可以是同一个模型） | 紫卡主读与词条窄读渠道（留空按上表回退） |

**优先级**：本地 OCR 已启用时总是走本地；本地 OCR 状态异常时也只走本地并停止，不转模型。否则 `riven_single_ocr` 开启走单模型，关闭走双路。单模型下紫卡主读留空、取不到或接口不兼容时直接停止并说明原因，不自动挑选，也不借用识卡或其它渠道；词条窄读和分歧复读不参与，已保存的值保留。识卡（配卡主读与装备文字）不受紫卡读取方式影响。

**提示词作用范围**：紫卡的两项提示词（紫卡主读 JSON、紫卡逐行窄读）只在双路模式下使用。单模型的首读与增强图不带文本提示词，位置复读使用内置提示词；本地 OCR 不用提示词。在单模型或本地 OCR 下保存或启用紫卡提示词，不会改变当前识别。

**切换**：单模型 / 双路在识图页选择后用保存条保存，保存成功即时生效、无需重载，页面随后重新读取后端状态确认；本地 OCR 只在本地 OCR 区块启停，选择单模型或双路不会安装、启用或关闭它。单模型不保证一次请求完成，也不代表准确率；本地 OCR 不把截图发给模型，但读取聊天图片、行情与资料仍按插件设置联网。

### 提示词草稿与同图对比

后台「紫卡分析 → 详细自定义」按「渠道 × 识别步骤」管理提示词（紫卡的两项只在双路模式下使用，见上节）：内置原版只读；复制原版后改写并「保存草稿」只是存档，线上照旧。「启用已保存草稿」和「恢复原版」是两个独立操作，各需再点一次确认；启用后只有该渠道的这一步改用草稿，恢复原版时草稿保留。固定方案可以查看和选择，查看、选择都不会启用。

「同图对比」用同一张 PNG / JPEG 图比较原版与候选提示词：「准备快照」只冻结图片和两侧提示词，不调用模型；再次确认「执行对比」后才把图片交给所选渠道，原版、候选各调用一次，同一快照只执行一次。这里的次数指插件对所选渠道的调用；模型 SDK 内部的 HTTP 重试与服务商计费不以此为上限。结果只说明能否按该步骤的格式解析，不判断读得对不对，也不会自动启用任何方案。

### 紫卡与配卡渠道的主动迁移

默认保留旧渠道配置，不在启动、刷新或读取状态时复制渠道或开启隔离。宿主首次加载新增 schema 时会补入 `vision_routes_isolated:false` 默认项；兼容与专用渠道值不变。后台「紫卡分析 → 渠道隔离（主动迁移）」显示当前是迁移前的兼容模式还是已严格独立；打开页面、读取状态或升级插件都不会迁移，页面分区本身也不代表已经迁移。点「预览迁移」只生成预览（列出保留的值、将复制的值和确认后留空即停止的规则，不写配置、不调用模型），再点「确认迁移」才写入；预览约 180 秒内有效、只能确认一次，识图页有未保存的渠道改动时不能确认。管理员须先核对预览，再主动确认：只把明确配置且可用的旧兼容渠道复制到留空专用项，已有专用项和旧兼容值保留；若旧配置依靠自动枚举、或渠道不可用，要求先手动选择，不代猜渠道。

确认后启用 `vision_routes_isolated`：紫卡与配卡只认各自专用渠道，留空则停止该任务，不再继承兼容主渠道；紫卡窄读留空只可沿用紫卡自己的专用主读，显式选择但不可用时不回落。两任务分别记录发送者冷却和失败退款，结果快照仍属于识卡；机器总并发预算继续共享（忙时两类仍可能互相等待），紫卡每次识别请求单独占位，覆盖该次完整读取流程。回滚同样需要预览和确认，只关闭隔离标记，不删除旧值或新选择。

迁移预览不调用模型、不写配置。配置或渠道可用性变化、预览过期、正在保存或识图（busy）、写盘失败时都不会生效，页面要求重新预览，不自动重试；成功后以重新读取的状态与路由为准。普通设置保存不能直接切换迁移状态，保存设置也会作废未确认的预览。迁移与回滚都不触碰本地 OCR 的开关、安装、模型路径或试识别。迁移接口与配置写入依据见 `core/webpanel.py`，路由和占位回归见 `tests/test_vision_migration.py`、`tests/test_vision_isolation.py`。本地紫卡 OCR 的默认关闭及失败不转云规则独立保留。

### 本地紫卡 OCR（默认关闭）

本地紫卡 OCR 已提供独立后端，只读取武器名和词条，不经过模型 API，也不用于配卡识卡。默认关闭；打开后紫卡图片只走本地路径，缺件、超时或识别不完整都会提示，不自动改走云端。关闭后沿用原有紫卡模型渠道配置。

部署管理、隔离识别进程与紫卡解析规则是插件自有代码，随源码按 GPL-3.0 公开；RapidOCR、ONNX Runtime 等第三方引擎、依赖 wheel 和模型文件**不随插件包分发**，由管理员在后台主动下载到独立环境或自行准备，各自适用其上游许可。

进入后台「紫卡分析 → 紫卡识别 → 本地紫卡 OCR」。先准备环境，再点「启用本地紫卡 OCR」。启停只更新本地 OCR 的开关。

- **一键下载并部署**要求插件宿主使用 64 位 CPython 3.12。支持 Linux x86_64 和 ARM64（glibc 2.28 及以上）、Windows x86_64，以及使用原生 ARM64 解释器的 Apple Silicon Mac（macOS 14 及以上）。点一次即可下载冻结依赖和模型、核对字节数和 SHA-256，并创建专用 Python 环境。后台自动保存路径并检查解释器、依赖版本、模型和可用内存。完成后显示「已部署（校验通过）」，需要修复时点「重新部署」。
- **手动使用已有环境**时，展开「高级：手动指定已有本地环境」，选择 RapidOCR，填写插件进程可访问的 Python 解释器和模型目录绝对路径，然后点「保存并检查」。保存路径会关闭本地 OCR，检查通过后可再次启用。

插件启动、打开页面和读取状态都不会下载资源或识别。维护页的「一键安装插件依赖」只安装 `requirements.txt` 里的插件依赖，不包含本地 OCR 组件。

**试识别**：启用后，可以在同一区块上传一张紫卡截图（PNG / JPEG / WebP，不超过 10 MiB），再点一次确认，插件所在机器执行一次本地识别。页面只显示武器名、词条、识别状态和原因：不调用模型 API、不估价、不查询市场，也不发到聊天。选图和预览都不识别，图片不写入浏览器存储。

冻结资源清单见 `core/data/local_ocr_assets.json`：四个平台各冻结 25 个 wheel，其中 16 个通用，9 个按平台选择。清单逐项记录版本、官方 PyPI 地址、字节数与 SHA-256。四端共用以下 3 份模型。手动环境检查要求 RapidOCR 3.10.0、ONNX Runtime 1.31.1；其它平台请准备与其系统和解释器匹配的 wheel。

| 模型文件 | SHA256 |
| --- | --- |
| `PP-OCRv6_det_small.onnx` | `090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f` |
| `PP-OCRv6_rec_small.onnx` | `6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884` |
| `ch_ppocr_mobile_v2.0_cls_mobile.onnx` | `e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c` |

模型地址及 SHA 来自 RapidOCR 3.10.0 自带的 `default_models.yaml`，下载源为 RapidAI 在 ModelScope 的对应版本。手动准备时请按冻结清单下载、用 `sha256sum` 核对，依赖仅从匹配平台的已核验 wheel 离线安装；不要让 pip 临时解析最新版本。

环境与模型应位于持久数据目录，例如容器内 `/AstrBot/data/plugin_data/astrbot_plugin_warframe_sdjkbot/riven-ocr/`：Linux 独立解释器为 `runtime/bin/python`，Windows 为 `runtime/Scripts/python.exe`，`models/` 放上述模型。模型不能放进插件源码目录。宿主机路径必须先挂载进容器，后台填写容器里实际可见的绝对路径。自动安装不会覆盖已有环境；失败时保留诊断，不删除用户目录、不自动重试重建。

识别使用 CPU（线程 2/1），同一时刻只运行一张图，每次调用独立进程并在结束时回收；超时上限 45 秒，图片限制 10 MiB / 2400 万像素。资源预检要求可用 RAM 至少 256 MiB，且可用 RAM 加空闲 swap 至少 1024 MiB，并受容器配额收紧。此门槛用于拒绝明显不足的环境，不是性能保证；swap 可以缓解内存压力，也可能增加磁盘等待。

只有 `accepted` 的结果才会在聊天里继续估价。聊天中结果为 `partial` 且读到词条时，列出武器名和词条供核对；其它情况提示原因。后台试识别对 `partial`（部分识别）和 `rejected`（未采信）都展示已读到的字段和原因，缺的字段标为未识别。这些结果都不进入估价，也不改用模型渠道；核对后可以发送文字紫卡分析指令。已测样本的结果不代表所有新图，整屏配卡识卡仍需另行验证。实现与检查依据：`core/local_ocr.py`、`core/local_ocr_worker.py`、`core/local_ocr_install.py` 及 `tests/test_local_ocr*.py`。

</details>

<details>
<summary>平台适配、消息权限与按钮</summary>

### 平台与按钮

QQ 官方群的按钮只填入输入框，用户再发送；官方私聊执行按钮可直接发送。游戏密语只用于复制到游戏。Telegram 可执行按钮、并在 SDK 支持时原生复制；Discord、KOOK、Slack Socket 可执行按钮，无法等价提供的操作显示文字入口。Slack Webhook 模式只有文字输出；飞书及其它未接通回调的平台使用文字/图片，NapCat 保持原有指令与 `-r` 密语。

**指令菜单**：AstrBot 支持指令注册时，插件注册 20 条英文指令（`/fissure`、`/sortie`、`/baro`、`/arbi`、`/wm`、`/wr`、`/relic`、`/damage`、`/subscribe`、`/wiki`、`/wfhelp` 等），由 AstrBot 同步到 **Telegram** 指令菜单和 **Discord** 斜杠指令，每条只回复一次。**QQ 官方机器人**不能自动同步：发送 `.菜单`（`.menu`）取得录入清单，由管理员在 QQ 开放平台管理端「高级设置」里按清单录入（指令类型选「指令」）；点选后指令填进输入框，带参数的补上名称再发送，群聊需要 @机器人。

识卡首张卡只显示识别结果与面板核验。启用「识卡伤害」且引擎就绪后，`scan_detail_mode=auto` 根据按钮能力决定按需计算或随回复计算，`lazy` 强制按需计算，`eager` 在配装通过核验后随回复计算。每份识卡记录绑定会话和原发送者，30 分钟后失效。Telegram 话题与 Slack 线程保留回复位置。

部署注意：

- **QQ 官方机器人**：按钮和「图片和按钮合并发送」都是 Markdown 消息，不支持 Markdown 的旧版 QQ 客户端可能无法正常显示，合并消息中的图片也可能受影响；遇到此情况可关闭 `qq_merge_image_actions`（图片改为普通图片单独发送）和 `qq_markdown_cards`（文字卡改发纯文字）。按钮与 Markdown 只在平台类型为 `qq_official`（WebSocket 接入）时启用；`qq_official_webhook` 接入仍是文字与图片输出。
- **Telegram**：「/」指令菜单里是上述 20 条英文指令；其余指令（中文或英文）作为普通消息发送。在群里直接发送这类指令时，在 BotFather 用 `/setprivacy` 关闭隐私模式，或把机器人设为群管理员。隐私模式开启时，普通群消息不会完整送达；可接收明确发给该机器人的命令（如 `/fissure@机器人用户名`）、满足条件的普通命令、通过该机器人发送的消息及相关回复，详见 [Telegram 官方 FAQ](https://core.telegram.org/bots/faq#what-messages-will-my-bot-get)。
- **Discord**：AstrBot 的 Discord 适配器会申请 Message Content 与 Server Members 两个特权 intent，需先在 Discord 开发者后台的 Bot 页面开启，否则网关会拒绝连接。上述 20 条菜单指令会出现在斜杠指令里；其余指令在频道里按 AstrBot 的唤醒前缀直接发送。
- **Slack**：默认输出文字卡（AstrBot 的 Slack 适配器上传图片尚不稳定：上传失败时整条消息会丢失）；指令加 `-t` 可强制出图，此时应用需要 `files:write` 权限。按钮需要 Socket 模式（Webhook 模式只有文字）。应用至少需要 `chat:write` 权限，Socket 模式的应用级令牌需要 `connections:write`。Slack 客户端会把「/」开头的消息当作斜杠命令，频道里请用「@机器人 指令」，私聊可直接发指令。

</details>

<details>
<summary>截图、模型与运行数据</summary>

## AI 相关说明

**插件本身不内置任何模型，也不代持任何 API Key。**

| 场景 | 用 AI 做什么 | 由谁提供 |
| --- | --- | --- |
| 识卡 / 紫卡截图识别 | 读取名称、容量、词条和面板。插件反推 MOD 等级并核验面板，伤害详情由独立引擎计算 | 你在 AstrBot 里配置的多模态模型 |
| 推荐 / 攻略类问答 | 走 AstrBot 平台的 LLM + 知识库 | AstrBot 平台，插件不参与 |

需要自己添加多模态渠道，再分别选择紫卡与配卡的专用配置。紫卡主读或配卡识卡显式指定后只用所选渠道；留空按上表兼容回退，回退到未指定的兼容主渠道时才自动挑选已添加的视觉渠道。插件会核对识别结果；模型能返回文字，不代表装备和数值已完整读对。

**开发过程**：这个项目的绝大部分代码是在 AI 辅助下完成的。由作者（Sky）提需求、提供截图和实测反馈，AI 负责写代码、核对数据、写测试和文档。所以代码里有大量「为什么这么写」的注释和防回归测试，用来弥补 AI 改动容易引入静默回归的问题。

## 隐私

- 插件由自己的 AstrBot 托管。查询会访问相应数据源。配置远程识别或计算服务后，请核对服务方的数据处理方式。
- 运行数据（群配置、订阅、外观设置、渲染缓存）写在 `data/plugin_data/astrbot_plugin_warframe_sdjkbot/`，不会进仓库。
- 使用模型读取方式时，识卡或紫卡会把**你发的截图**交给对应任务配置的模型服务商；启用本地 OCR 时，紫卡读取在插件所在机器完成，读取失败不会改用模型。需要使用本地部署或自建的模型服务时（属于模型渠道），请明确选择对应渠道，并按当前读取方式核对留空项的行为；双路兼容模式下的自动选择可能使用多个已添加的视觉渠道。
- 读取聊天里的图片时有大小、超时与跳转次数限制；每一跳按实际域名决定是否带 QQ 请求头，不向非 QQ 地址携带 QQ Referer。个别图床或外链可能读取失败，请直接发送原图。
- 识卡对齐失败时**默认不留存截图**；只有在配置里开启 `scan_debug_save` 才会把截图存到运行目录的 `scan_debug/`（最多 3 张，可直接删除）。
- 运维面板只有登录 AstrBot 后台的管理员能打开；订阅里的会话与订阅人标识（群号、QQ 号或平台 OpenID）默认打码。

</details>

## 在本地核对

请在完整源码目录使用 Python 3.10 或更新版本，建议先建立虚拟环境。两版共用同一套测试、夹具与检查脚本。市场安装包只包含运行文件。

```sh
python -m pip install -r requirements.txt -r scripts/requirements-dev.txt
python -B tests/test_distribution.py --projected
python -B tests/test_core_boundary.py --each
python -B scripts/run_checks.py all
```

- 快速检查核对插件身份、视图、66 条主指令和 132 个示例，覆盖玩家工具、时间规划、数据来源、样式分享与界面隔离。
- 模块检查会逐个尝试在界面不可用时加载业务模块，便于定位导入顺序问题。
- 完整检查分开报告代码回归与数据健康。只查代码可把 `all` 换成 `regression`。安装 Node.js 与 Chrome 或 Chromium 可运行交互与布局测试。需要核对语言和字库时，将 `SDJK_AUDIT_PACKS` 指向离线资源包目录。请同时检查结果中的跳过项。

测试使用临时目录和模拟记录，无需登录游戏。反馈测试问题时，请注明使用的是文字模式还是图片模式。

## 数据来源与许可

| 数据 | 来源 | 说明 |
| --- | --- | --- |
| 世界状态 | DE 官方 `api.warframe.com` | 实时接口 |
| 掉落表 | [WFCD/warframe-drop-data](https://github.com/WFCD/warframe-drop-data) + DE 官方掉落页 | MIT |
| 物品 / 武器基础面板 | [WFCD/warframe-items](https://github.com/WFCD/warframe-items)（MIT）+ DE 官方 Public Export | 数据源头为 DE |
| MOD 等级与逐级数值 | DE 官方 Public Export（`ExportUpgrades`） | 数据源头为 DE |
| 武器攻击形态、灵化形态与进化、CO 分类、回响加成、Archgun 面板 | [wiki.warframe.com](https://wiki.warframe.com) 的武器数据模块、各武器灵化页与「Condition Overload (Mechanic)」攻击目录 | CC BY-NC-SA 3.0；各文件 `_meta` 写明 wiki 快照 |
| MOD 互斥 / 条件叠层 / 不兼容武器 | 英文 wiki `Module:Mods/data` + DE 官方 Public Export + [warframe-public-export-plus](https://github.com/calamity-inc/warframe-public-export-plus) | CC BY-NC-SA 3.0 / MIT |
| 常用敌人数值 | 英文 wiki `Module:Enemies/data` + [warframe-public-export-plus](https://github.com/calamity-inc/warframe-public-export-plus)（wiki 未写的护盾 / 护甲） | CC BY-NC-SA 3.0 / MIT |
| 中文译名 | DE 官方 Public Export（经 [warframe-public-export-plus](https://github.com/calamity-inc/warframe-public-export-plus) 整理） | 数据源头为 DE |
| 紫卡词条池（「词条范围」可出词条） | DE 官方 Public Export + [warframe-public-export-plus](https://github.com/calamity-inc/warframe-public-export-plus)（词条正负与限制）+ 自有 warframe.market 挂单抽样 | MIT / 数据源头为 DE |
| 市场价 / 拍卖 | warframe.market | 所有查询与后台抓取共用一份额度：普通接口低于 3 次/秒，拍卖搜索更严格；遇 429 或 `Retry-After` 暂停（见上文「行情额度」） |
| 赏金轮换 / 钢铁侵袭 | [browse.wf](https://browse.wf) | calamity-inc 开源项目 |
| 仲裁排期与社区实测 | [arbi.wf.wiki](https://arbi.wf.wiki) | 社区站点，非官方 |
| 元素加成、奸商历史、资料卡文本（简介 / 效果 / 获取，经摘录、翻译与重排）、紫卡取消前的旧倾向（只用于识别旧截图；游戏内倾向自 2026-10 起统一为 1.2，插件按 1.2 计算） | [wiki.warframe.com](https://wiki.warframe.com) | [CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/)；仅这些数据适用，代码另按 GPL-3.0 |
| 字体 | Noto Sans CJK SC 子集（© Adobe） | SIL OFL 1.1，全文与子集化说明见 `core/data/fonts/OFL.txt` |

- **算法参考**：赏金「小帐篷」推算参考了 [calamity-inc/wf.browse.oracle](https://github.com/calamity-inc/wf.browse.oracle) 公开的算法（种子与洗牌步骤与其一致）。该仓库没有附带许可证；本插件用 Python 另行实现，没有拷贝其源代码文件。
- **伤害计算**：以 [magenie33/wfsim](https://github.com/magenie33/wfsim)（AGPL-3.0-or-later）为对照基准交叉核对公式，未复制其源代码。早期版本的部分派生数据表取自其整理的数据，**v1.2.7 起改为从上表所列来源重新生成**（生成器见 `scripts/build_*.py`），wfsim 只作交叉核对。例外：MOD 等级表里 4 张卡的少量字段（晕眩弹药的触发几率、三张半自动炮轰的卡面说明）DE 原文没能解析成计算字段，沿用旧表并在数据里标 `_legacy_fields`（数值与 DE 原文一致）；Primed Deadly Efficiency 的持续时间 wiki 写 16.5 s、DE 写 17 s，暂未裁定，标 `pending`。
- **插件图标**以 Warframe 官方 Fan Kit 的 `LotusEmblemIcon` 为原型，采用银灰配色和透明背景。原素材版权归 Digital Extremes。本项目仅用于非商业粉丝创作，与 DE 没有隶属关系，未获官方背书。
- **代码许可**：GPL-3.0（见 `LICENSE`）。
- **非官方声明**：Warframe 与相关商标、游戏图标、名称与译文归 Digital Extremes 所有。本插件是粉丝作品，与 Digital Extremes 无关。

### 第三方许可声明（MIT）

随包数据有一部分由以下 MIT 许可项目的导出整理而来，按其许可附上版权与许可声明：

- [WFCD/warframe-items](https://github.com/WFCD/warframe-items)：Copyright (c) 2017 Kaptard
- [calamity-inc/warframe-public-export-plus](https://github.com/calamity-inc/warframe-public-export-plus)（固定提交 `513105d`）：Copyright (c) 2024-2026 Calamity, Inc.；Copyright (c) 2026 AMelonInsideLemon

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
