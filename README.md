# Trimate

**跑完打开地图，看看今天点亮了哪条新路。** Trimate 在你的电脑上整理训练日历、跑步足迹、身体指标和计划。日常查看无需 AI 客户端或模型密钥。

[下载 Trimate V1.22.0](https://github.com/haoqizhu1998/Trimate-Engine/releases/download/V1.22.0/Trimate-V1.22.0.zip) · [安装说明](INSTALL.md) · [版本更新与校验文件](https://github.com/haoqizhu1998/Trimate-Engine/releases/tag/V1.22.0)

**直接打开网页**　完整解压安装包，双击对应文件。首次运行需要联网安装依赖。保留命令窗口，浏览器会打开本机网页。

| 系统 | 双击打开 |
|---|---|
| macOS | `install/macOS/打开Trimate.command` |
| Windows | `install/Windows/Open-Trimate.cmd` |

已有档案会自动打开。首次使用请按提示建档，再手动记录训练或连接自己的运动设备。开启佳明后台同步后，新入库的户外跑步可以自动点亮[探索地图](#本机-web-与-deepseek)。

**从旧版升级**　先按 Ctrl+C 停止旧服务并备份档案，再将新版完整解压到一个新文件夹。双击新文件夹里的启动文件，使用原来的数据目录。看到「今天」「训练记录」「日历与计划」等六个入口，即可核对原有记录。[升级与故障处理](INSTALL.md#更新与故障处理)

**也可以把下面这句话交给 DeepSeek Harness 或 WorkBuddy 桌面端。** 安装助手请先读 [INSTALL.md](INSTALL.md)，下载并校验正式版，无需克隆仓库。

> 请从 https://github.com/haoqizhu1998/Trimate-Engine 安装 Trimate，并引导我开始使用。

## 开源与个人数据

Trimate 的产品源码、Agent/Skill、数据库结构、合成测试和公开文档采用 [Apache-2.0 许可证](LICENSE)。全部 Agent 与 Skill 均由 Trimate 项目直接维护；版权与商标边界见[版权说明](NOTICE)。依赖项和外部设备服务各自适用其原有条款；本项目不隶属于 Garmin 或 COROS。

仓库和发布包不包含任何人的训练记录、身体数据、设备登录会话或 API 密钥。每位用户在自己的电脑上建立私有数据目录并连接自己的设备；上传源码或 ZIP 到 GitHub 不会同步用户数据。公开提 Issue 或贡献代码时请使用合成数据，参见 [贡献指南](CONTRIBUTING.md) 和 [安全说明](SECURITY.md)。

当前安装包尚未完成 Windows 实机及 DeepSeek Harness / WorkBuddy 新用户端到端验收；支持附件的普通 GPT 网页对话也无法单凭 ZIP 安装本机 MCP。当前可用范围与限制见下文和 [普通用户交付](docs/workbuddy-consumer-install.md)。

GPT/Codex、DeepSeek Harness、WorkBuddy、Coze 是平行的对话载体；佳明、高驰是平行的设备数据来源。设备连接、标准化、去重和分析属于产品通用能力，不绑在某个载体上。佳明中国区与国际区均支持本机自动入库，国际区通过每位用户自己的官方 Personal API Key 连接；高驰有官方 MCP 在线查询及试验性本机轮询，真实账号链路仍需验收。见[设备连接能力](docs/device-connections.md)。

产品提供训练与一般健康指导，不提供疾病诊断、治疗、处方或紧急监护。疼痛、疾病、肿胀或日常功能受限会触发确定性安全规则，并建议用户寻求合适的专业帮助。

## 当前状态

V1.22.0 在「日历与计划 → 耐力教练」提供 1–52 周逐日安排、赛事优先级和课后反馈。先预览，确认后保存在本机。参见[全周期排课方法](docs/season-methods.md)。启动器会检查已安装的网页文件，发现旧界面或缺失文件时重新安装。参见[版本说明](docs/releases/V1.22.0.md)。需要核对训练分析的依据时，可使用[只读方法检索](docs/method-knowledge-retrieval.md)。

有氧持续跑会并列展示强度控制、过程稳定性和后程耐力维持，标明时间对齐、数据覆盖和可比性限制。

阶段 0–5 的本地功能和自动化测试已完成到仓库现有范围。阶段 5.5 已实现以下本地自动闭环：

- Garmin 中国区和国际区独立凭据、只读轮询；
- 私有 SQLite、内容寻址的原始证据和不可变分析快照；
- 仅在标准记录实际变化时自动运行确定性日报/周报和安全规则；
- 持久化通知 Inbox、macOS 系统通知、失败重试与崩溃恢复；
- `launchd` 用户级后台调度器，以及查询、强制运行、安装和卸载 CLI。
- 面向 GPT/Codex 等宿主的本地 stdio MCP：统一能力目录、引导与档案摘要、活动/数据质量/报告、目标和计划、Check-in、恢复/营养/赛事、成长画像和每日决策，以及受审批的手动同步与通知已读。敏感的凭据、文件路径、恢复/删除和后台安装仍只在本机管理入口。
- 私有结构化训练喜好：先预览并确认，再进入成长画像；新计划可读取偏好，单次输入优先，旧计划在偏好变化后提示复核。
- 七天训练计划参考最近四个七天窗口：连续训练且低风险时可预览条件性增量，较轻周可向稳定训练量回归；突增、中断或状态未知时维持谨慎预算。预算和实际排课分别展示，未来周仍逐周复核与确认。
- 耐力教练按近期习惯生成整段日历。每周可重排，保留历史和锁定课。自动轻微减量需要先开启，重要调整单独确认。
- 多周专项重点轮换：预览 2–12 周方向，首周生成可确认的七天草案；赛前一周与比赛周有保守减量提示，后续周重新评估数据与安全状态后再预览、确认。
- 用户临时改课：可预览本周单节课的跳过、缩短、低强度换项目或挪动；自动同步的新活动若落在已批准计划周内，会发出复核通知，具体改动经用户确认后保存为新版本。
- 新活动与课表核对：同日或相邻一天的活动会形成唯一、跨日或有歧义的候选关系，并列出额外活动；用户核对完成状态、RPE 和疼痛后再确认写入，设备数据不会自动判定完成。
- 单次训练分析：`analyze_session.structured_report` 返回统一六栏报告材料，并按跑步、户外/室内骑行、泳池/公开水域游泳、铁三或骑跑转换选择项目模块；只呈现已记录或可核算的指标，高级指标和主观信息的缺口明确列出。详见[分析输出契约](docs/workout-analysis-contract.md)。
- 周训练执行闭环：周报汇总每节活动的自动识别课型、执行趋势与证据限制；已确认计划课单独统计覆盖和状态，未核对活动不计完成。计划复核和新版七天草案沿用同一份证据摘要，单次表现变化不会自动改课。详见[周训练执行契约](docs/weekly-training-review-contract.md)。
- 今日训练决策会读取当天已批准课表，按常规、轻松或暂停给出逐节执行或改课预览路径；骑跑转换需要整体复核。确认决策只保存选择，课表变更仍需另行预览与确认。详见[今日决策契约](docs/daily-decision-plan-contract.md)。
- 多项目赛事预览按泳、换项、骑、跑逐段计算目标与累计时间，检查用户提供的赛道背景及已演练补给的可取用时点；仅核算执行条件，不预测完赛成绩。详见[赛事执行方法](experience/docs/race-execution-methodology.md)。
- 复训评估增加活动中、活动后和次日症状反应核对；缺少反应证据时不自动升级阶段，也不套用固定训练量百分比。需暂停进阶的信号会建议专业评估。详见[复训方法与边界](experience/docs/return-to-training-methodology.md)。
- 营养工具可读取最新已批准课次和完整砖课时长，标明近期体重证据来源，并给出只读补给练习参考。饮水和钠每小时数值只显示用户声明的已演练摄入量；出汗率不直接转成饮水目标。餐食估算只能使用用户本次提供的材料，产品尚无饮食日志、长期能量账本或餐单写入。详见[补给方法](experience/docs/fueling-methodology.md)。
- 昨日训练与今日分析默认完整展开“训练总结、身体状态、当前训练目标、详细数据分析、原因分析、未来建议”；昨日按用户时区取该日活动，今日结合只读训练决策预览与数据新鲜度。用户要求简短时才压缩。
- 可连接 Codex app-server 的 MCP 重载命令：`athlete-growth mcp-reload`；桌面嵌入式会话若无控制 socket，命令会提示需要重启，详见 [GPT 对话接入](docs/chatgpt-mcp.md)。
- 高驰 COROS 官方 MCP 的中国区在线连接与本机试验性轮询见[设备连接](docs/device-connections.md)。本机同步依赖官方 OAuth helper 和机器可读的活动列表，真实账号链路尚需验收。
- 佳明国际区通过[官方 Personal API](https://developer.garmin.com/gc-developer-program/personal/personal-api/)接入；Key 只由每位用户在本机隐藏输入，连接成功后新增自动同步策略。国际区真实账号链路仍需用户自行验收。
- 松拓、华米/Amazfit、华为运动健康及苹果健康支持用户授权本机桥接后按需主动查询，并将结果校验、去重写入私有库。华米 ZeppBridge 还可选后台轮询。苹果健康需要 iPhone HealthKit 采集端和 Mac 本地库；四种桥接均待真实账号/设备验收，见[设备扩展](docs/device-connection-expansion.md)。

尚未实现：ChatGPT 网页端插件的账号侧安装与远程连接、Coze 适配、面向外部的 HTTP/OpenAPI 传输；通用交付 ZIP 内含双平台本机引擎安装文件，但尚未完成 Windows 实机、DeepSeek Harness / WorkBuddy 客户端及全新机器验收，跨对话常驻仍需宿主配置；OAuth/OIDC 与官方 Garmin 商业 Push；邮件和移动端投递；Linux systemd 安装器；独立移动端；托管、多用户常驻服务。本地 MCP 适配器不等于 ChatGPT 插件已经安装。当前目标共创需要用户/对话宿主补充类型等字段；目标支持新增、替换、删除的预览与确认。计划支持近期训练暴露约束的 7 天排课、重点轮换预测、目标变化复核和新版草案，另有独立保存的多周逐日展望，未来周需复核。

本仓库没有声称已经在某位用户的 Mac 上完成 Garmin 登录或真实后台安装验证。真实使用仍需用户亲自完成登录或 Key 授权、首次检查，并明确选择是否安装 `launchd`。

本地 MCP 与 ChatGPT 私有连接方式见 [GPT 对话接入](docs/chatgpt-mcp.md)。确认类工具必须在用户看过草案并明确同意后调用；现有本地 MCP 只强制草案版本和两步流程，尚不能独立证明真人已经同意，因此不应把它当作可直接暴露公网的远程授权方案。

能力入口与风险分级见 [ADR 0009](docs/adr/0009-host-neutral-capability-catalog.md)。Codex 桌面端可从 `get_capability_catalog` 和 `get_onboarding_status` 开始，不必先学习 CLI 命令。

Trimate Agent 是项目常驻的产品对话入口。产品登记 17 个 Skill，均配有当前产品工具入口；发布包可为 DeepSeek Harness / WorkBuddy 安装专用工作区、常驻入口、原生 Skill 和 MCP，详见 [双宿主部署](docs/deployment-codex-harness-workbuddy.md)。跑姿视频分析需要本机额外安装视觉依赖和姿态模型。WorkBuddy 当前对话可读取通用包，跨对话常驻配置仍待客户端验收；Coze 适配和跨模型行为评测仍待实现。用法见 [Trimate Agent 与 Skill](docs/agent-skills.md)，设计决策见 [ADR 0012](docs/adr/0012-always-on-training-partner-entry.md)。

成长决策第一版可从对话中读取私有画像、预览并确认今天的训练方向、记录实际反馈；重复的个人反应只会产生候选适应，经用户确认后才改变低风险日的默认建议，不自动改写训练计划。边界见 [ADR 0011](docs/adr/0011-evidence-bound-growth-decisions.md)。

## 自动闭环怎样工作

```text
Garmin/设备先把数据上传到产品可访问的来源
  → 本机 Worker 按策略轮询
  → 原始证据 + 标准记录写入私有保险库
  → 只有实际变化才触发确定性分析
  → 按策略进入本地 Inbox，并可发送 macOS 系统通知
```

本地后台只在 Mac 开机且用户已登录时运行，不是全天候云服务。睡眠、关机或断网期间不会处理；Mac 唤醒、重新登录或网络恢复后，后续轮询会按配置的回看窗口补拉。默认回看 3 天，可用 `--lookback-days` 调大。

## 安装与初始化

普通用户请按[安装说明](INSTALL.md)下载对应版本的 ZIP。以下为源码开发步骤。

日报、周报和每日决策预览可展示夜间 HRV 的最近一晚与滚动对比；测量口径、样本要求和训练解释边界见 [HRV 方法](experience/docs/hrv-recovery-methodology.md)。

要求 Python 3.12 或更高版本：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
. .venv/bin/activate
```

激活后，本页后续的 `athlete-growth`、`python`、`ruff` 和 `pyright` 命令都会使用该虚拟环境。每次打开新的终端并进入项目目录后，都要重新运行 `. .venv/bin/activate`。

私有数据目录建议放在源码仓之外。省略 `--data-home` 时，程序依次使用 `ATHLETE_GROWTH_HOME` 和 `~/.athlete-growth`。

**使用网页时可跳过下面的建档命令**，首次打开网页会引导建档。仅使用命令行的新用户可以把示例中的昵称和时区换成自己的，再运行以下命令。

```bash
athlete-growth init --name "Demo Athlete" --timezone Asia/Shanghai --units metric
athlete-growth status
```

### 本机 Web 与 DeepSeek

打开「今天」即可看到下一步。第一次使用时接入记录，训练前查看体感和课表，训练后回看最近一次运动。已安装源码依赖时，在项目目录运行以下命令即可使用。

```bash
. .venv/bin/activate
PYTHONPATH=src python -B -m athlete_growth.interfaces.cli.main web --open
```

已安装当前源码时也可用 `athlete-growth web --open`。服务只监听 `127.0.0.1`，默认自动选端口。只在本机使用本次生成的临时入口，勿分享或通过代理公开。保持终端开启，按 Ctrl+C 停止。可以用 `--data-home` 指定私有数据目录。

**第一次打开**时，填昵称并核对自动识别的时区，确认后才会在本机创建公制档案。已有档案会直接打开。目录有不明内容、数据库丢失或配置损坏时，建档流程不会覆盖已有档案。

| 想做什么 | 从这里开始 |
|---|---|
| 第一次记录训练 | 在「今天」选「连接运动设备」，按来源完成授权和首次同步。也可「从文件导入」或「手动记录训练」。手动记录只需选项目，再填时长或距离。 |
| 决定今天怎么练 | 在「今天」查看当天课表，点「记录今日体感」分三步填写。保存后选「看看今天怎么练」。已有身体风险提示时，首页优先显示提醒。 |
| 复盘刚结束的训练 | 点「查看训练复盘」，看本次表现、历史对照、设备分圈和可用的 FIT 分钟指标。选「记练后感受」可补充身体状态笔记，笔记和完整体感签到分别保存。 |
| 看跑过的地方 | 佳明跑步可点「看本次足迹」。在「探索地图」切换城市迷雾、跑步足迹和热力图，按时间回放，或回到对应训练复盘。 |
| 回看一段时间 | 「今天」的「近 7 天」可点每天的柱形，或点「对比前 7 天」。一天多练只计一个训练日。任一时段没有活动或有记录缺时长时，不计算时长差。 |
| 找以前的训练 | 「训练记录」按月浏览，可按名称、运动细分、年份、日期和设备筛选。切到「年轮与趋势」可选项目和日期范围，点年轮刻度查看当天记录。 |
| 制定计划或核对课次 | 「日历与计划」中的「恢复与计划」可确认目标、安排一周、核对课次，查看 7、28 或 90 天的恢复趋势。完成状态由本人确认。 |
| 回顾训练周期 | 「日历与计划」中的「训练日历」支持周、月、季、年回顾和同日身体数据。安装 Swift 的 macOS 还可生成全项目海报。 |
| 看身体变化 | 「身体数据」按日期和来源查看睡眠、心率、压力、身体电量、步数、体重、HRV、体感签到和笔记。展开来源可核对读数。 |
| 查找更多功能 | 「训练助手」提供常用任务、搜索和「浏览全部功能」。包含当前 74 个产品工具的入口和确认步骤，其中 51 个只读。未完成的草案可以继续预览。 |
| 管理档案或同步 | 点右上角头像。「档案与偏好」保留排课偏好、笔记、专项阈值和成长记录。「设备与同步」可查看来源、同步时间和策略、设备、活动详情覆盖情况及数据清单。 |

顶部放大镜或 ⌘ K / Ctrl K 可在本机按训练名、日期或关键词搜索。页面内返回可恢复训练列表的筛选、排序与所选记录。浏览器刷新会清空本页的导航状态。

训练和身体记录按档案时区展示。全历史指当前档案已入库的有效记录。活动按开始时间归日，睡眠等指标优先采用明确的归属日期。身体数据页优先显示独立测量，重复的每日摘要不叠加。无有效数值的记录不记作零。未标时段的旧 HRV、夜间测量和设备周均值各自显示。数据清单包含缺读数的记录，因此记录数可能高于有读数的天数。

设备按本机记录中可区分的标识分组。名称通过活动资料或有限抽样核对的设备文件识别，无法识别时保留匿名标签，不向页面提供序列号。不同来源的历史记录不代表账号当前有有效授权。默认档案切换后需重启网页服务。

- 看板和地图只读默认档案。查看日历、恢复趋势和课表，或从「训练助手」按场景选择产品工具。工具目录来自当前引擎。签到、改课等先生成预览，保存时须再次核对并确认。部分目标与课表的预览会保留草案，创建草案也须确认。首页在前台时会检查记录变更，正在填写的表单不会自动重置。
- 「设备与同步」可以查看同步策略和最近结果。「核对并同步」按所有已启用的策略执行，按日期查询的来源另有入口。刷新网页只会重新读取本机记录。后台同步仍由现有的设备和调度配置负责。设备登录、授权、安装后台任务、导出、恢复、删除档案及跑姿视频暂存仍使用本机管理命令。
- 「探索地图」从当前有效的佳明跑步记录及其原始定位证据生成城市迷雾、跑步足迹和热力图。初次载入会解析历史轨迹，后续在服务内存复用。地图页面在前台时约每 15 秒检查一次本机记录，重新进入时读取最新数据。未开启网页时无需另设地图任务。田径场跑和超长距离跑有定位即可点亮地图。室内跑、跑步机、虚拟跑及缺少定位的跑步计入跑量，不画路线。
- 默认显示近 365 天，可选全部历史或单月。累计点亮面积按所选时段、地区和半径，以约 50 米网格估算并去重，包含水面和路外区域。区域按轨迹与参考点的距离分组，不等同于行政边界。点「看看新区域」可定位金色区域，表示该次跑步相对同区所有更早可用轨迹新增的网格。跨月重复跑不重复算新增，缺失的历史定位可能使估算偏高。
- 可选在命令末尾加 `--maps-dir "/path/to/private/maps"` 使用自己旧版 `running-map.html` 的离线底图，默认从档案 `reports` 读取。仅提取底图图层与地名，忽略旧跑步记录和脚本。无街道底图的区域照常显示轨迹。独立 HTML、GIF 和图片仍是原来的静态快照。底图版权归 [OpenStreetMap 贡献者](https://www.openstreetmap.org/copyright)（ODbL），由 Geofabrik 提供，概览地理数据来自 Natural Earth。
- 首页「同路线复盘」从最近 12 次至少 800 米的跑步中，找出最近一次能与更早日期对照的记录。也可以在任意跑步详情里点「找相似路线」。按运动里程、起终点、沿途采样偏移和前进方向筛选。匹配不代表路线完全一致或体能进步。首次使用可能需要解析历史文件。
- 点右上角头像，在「DeepSeek 设置」输入 [DeepSeek API Key](https://platform.deepseek.com/api_keys)。默认仅存于本次服务内存。可选保存到仓库外的档案目录 `secrets/web-deepseek.key`，这是明文文件，macOS/Linux 权限为 `0600`。也支持在启动前设置 `DEEPSEEK_API_KEY`。本次输入优先于环境变量，环境变量优先于文件。
- 「DeepSeek 解读」先在本机展示问题、所选训练摘要和解读规则。问题原文也会发送，请勿填写身份信息或密钥。程序不附带 GPS 轨迹、设备编号或原始文件。确认后才会直连 DeepSeek 的 `deepseek-flash`，高风险或缺少证据时会停止。预览 5 分钟有效，发送前会重新核对数据。
- 每次输出最多 640 tokens。程序用 0.01 美元作为单次调用的估算门槛，实际扣费以 [DeepSeek 账单和定价](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/) 为准。失败不自动重试。本次服务在内存中保留最近 20 条成功结果，输入相同时复用，更改密钥设置或重启会清空缓存。

### 连接设备

如果尚未建立 Garmin 中国区本地会话，再运行：

```bash
athlete-growth garmin-cn-login --email "account@example.invalid"
```

密码和 MFA 验证码只在本机隐藏输入。不要把密码、验证码或会话文件内容粘贴到聊天、日志或 Git。

国际区用户在[佳明国际区设置页](https://connect.garmin.com/app/settings/personalApiToken)创建自己的 Personal API Key，再运行 `athlete-growth garmin-global-connect`；Key 也只在本机隐藏输入，产品不会把中国区会话用于国际区。

Garmin 中国区活动同步会按活动 ID 读取完整活动页、分圈、分段、心率/功率区间及逐点详情，并把可下载的原始 FIT 压缩包保存在私有 Raw Vault。分析常用的分圈字段进入规范化记录；路线和逐点原始响应不会直接暴露给对话模型。某些活动没有设备原始文件或 Garmin 端点不可用时，记录会标记缺失部分。已完整同步且列表摘要未变的活动会跳过详情请求。

升级前已同步的旧活动仍只有汇总；要补齐已入库活动的历史详情，在本机运行：

```bash
athlete-growth sync --backfill-existing
```

如需同步未曾入库的日期，再使用 `sync --start YYYY-MM-DD --end YYYY-MM-DD`。长日期范围会按 28 天分批持久化，重复运行按活动 ID 去重。命令结果和 `automation-status` 的 `activity_detail_coverage` 会分别显示完整、部分及仅有汇总的 Garmin 活动数。历史补同步可能请求大量活动详情，耗时取决于历史活动数和 Garmin 服务响应。

## 开启并检查自动化

保存默认策略：Garmin 中国区、每 30 分钟、回看 3 天、`actionable-digest`、本地 20 点摘要、启用。

```bash
athlete-growth automation-configure
athlete-growth automation-status
athlete-growth automation-run-once --force
athlete-growth notification-list
```

确认登录、首次运行和状态都正常后，用户可明确选择安装 macOS 后台任务：

```bash
athlete-growth automation-install-macos
```

安装器创建当前用户的 `launchd` Agent；它每 5 分钟唤起一次检查，真正同步仍服从策略中的 `--interval-minutes`。暂停策略或卸载后台任务：

```bash
athlete-growth automation-configure --disable
athlete-growth automation-uninstall-macos
```

自定义示例与故障排查见 [自动化运行手册](docs/operations.md)。

## 通知策略

`automation-configure --notification-mode` 支持三种当前已实现的精确语义：

- `actionable-digest`：中/高风险立即进入投递；低风险或未知风险延后到 `--digest-hour` 指定的个人资料本地小时。当前不承诺跨多个批次合并成一条摘要。
- `all`：每个产生真实数据变化的批次都立即创建通知。
- `off`：仍保存确定性分析快照；在 `off` 期间产生的新分析不创建新通知，之前的 Inbox/历史和待投递项不会被删除，但待投递项在 `off` 期间不会发送。重新启用通知后，仍待投递且已到期的项目可以再次进入投递队列。

没有真实数据变化时，三种策略都不会重复分析或通知。系统通知投递采用至少一次语义和指数退避；极少数情况下，macOS 已接受通知但进程来不及保存回执，恢复后可能重复显示一次。

## 常用手动流程

```bash
# 文件采集与主观状态
athlete-growth import-file activities.csv
athlete-growth import-file /path/to/suunto-activity.fit --source suunto
athlete-growth import-file /path/to/apple_health_export.zip --source apple-health
athlete-growth check-in --at 2026-10-26T08:00:00+08:00 \
  --fatigue 3 --soreness 2 --pain 0 --mood 8 --motivation 8 --rpe 5

# 确定性报告和质量检查
athlete-growth today --date 2026-10-26
athlete-growth weekly --end-date 2026-10-26
athlete-growth data-quality

# 目标与约束计划
athlete-growth goal-add --type race --title "10K" --priority 5 --deadline 2027-01-01
athlete-growth plan-create --goal-id GOAL_ID --start-date 2026-10-26 \
  --available 0:45,2:60,5:90 --unavailable 2 --max-weekly-minutes 120 --sport running

# 数据权利
athlete-growth export profile.zip
athlete-growth backup
athlete-growth restore profile.zip --target-home /path/to/new-private-vault
```

Garmin 中国区连接器读取活动详情与原始文件、每日汇总、步数、睡眠、HRV、心率、压力、身体电量和体重。它依赖本地 `python-garminconnect` 网页会话，是非官方接口，可能因服务或账户策略变化失效。国际区连接器使用佳明官方 Python Personal API 客户端，保存原始活动 FIT ZIP，并规范化可解析的分圈和健康数据；逐点数据保留在私有原始文件中。两种来源均不会写回 Garmin；文件导入仍是离线兜底。

## 验证

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
ruff check src tests scripts
pyright src
python -m compileall -q src scripts
PYTHONPATH=src python -m athlete_growth.interfaces.cli.main --help
```

测试使用合成 Fixture，不依赖个人真实数据。真实 Garmin 登录、网络可用性、通知权限和长时间后台稳定性必须在用户自己的环境中另行验收。

## 文档与边界

- [自动化运行手册](docs/operations.md)
- [新手与模型宿主引导](docs/onboarding.md)
- [技术架构](docs/architecture.md)
- [能力地图](docs/capability-map.md)
- [当前分工评审与 Skill / MCP 逐项明细](docs/skill-mcp-capability-inventory.md)
- [方法、执行与统一工具契约](docs/adr/0015-method-execution-contract.md)
- [路线图与交付状态](docs/roadmap.md)
- [产品、研发过程与个人数据分离](docs/adr/0001-separate-product-process-and-personal-data.md)
- [一般健康、安全与 AI 边界](docs/adr/0002-general-wellness-safety-and-ai-boundaries.md)
- [可靠的自动同步、分析与通知闭环](docs/adr/0008-durable-automatic-data-loop.md)

源码、Schema、合成测试和公开技术文档属于产品仓；真实数据库、原始健康数据、会话 Token、缓存、导出、备份和日志属于被 Git 忽略的私有数据保险库。产品代码和研发流程不依赖任何个人数据，也不依赖私有产品运营材料。
