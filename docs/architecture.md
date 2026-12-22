# 产品技术架构

白板风格详图见[AI Trimate架构流程图](training-partner-whiteboard.md)；跨领域复用版本见[可复用的 Agent 产品架构蓝图](reusable-agent-product-architecture.md)。

## 1. 当前架构

Trimate 是本地优先的 Python 模块化单体。对话由产品常驻 Agent 接收，按意图选择 Skill。宿主用 MCP 调用本机工具，应用用例完成读取、计算和经确认的写入。换宿主、换设备和新增训练分析方法可以分别迭代。

| 要改的内容 | 主要位置 | 责任边界 |
|---|---|---|
| 对话行为、训练方法、输出要求 | `experience/agent.md`、`experience/manifest.json` 和场景 Skill | 只保存通用方法。用例读取个人目标、偏好、历史和反馈 |
| 客户端对接 | `interfaces/mcp/`、`interfaces/host/`、`packaging/` | 校验输入，组装服务，对外返回有界结果。宿主共用能力目录 |
| 成长与决策 | `application/learn/`、`application/plan/`、`application/preferences.py` | 记录依据，生成候选，确认后保存版本。安全规则优先 |
| 训练分析 | `application/performance/`、`application/report/` | 单次复盘和周报共用执行判断，报告按场景选取证据 |
| 设备与存储 | `ports/`、`adapters/`、`application/ingest/`、`application/automation/` | 设备适配器读取来源，采集用例去重，存储实现负责事务与持久化 |

表内 Python 模块路径相对 `src/athlete_growth/`。仓库根目录的 `experience/` 存放产品内容，Python 包内的 `experience/` 负责加载与构建。用户安装入口见 [INSTALL.md](../INSTALL.md)，宿主支持范围见[双宿主部署](deployment-codex-harness-workbuddy.md)。

## 2. 系统关系

下图表示运行时调用和数据流。同步可以独立于用户对话运行。

```mermaid
flowchart TD
    User[用户] --> Host[Codex / DeepSeek Harness / WorkBuddy]
    Host --> Agent[Trimate Agent]
    Agent <--> Skills[按需加载场景 Skill]
    Agent --> MCP[本地 stdio MCP]
    MCP --> Facade[宿主能力入口]
    Facade --> Use[训练分析 / 目标计划 / 成长决策]
    CLI[本机 CLI] --> Use
    User --> Web[本机 Web]
    Web -->|只读看板和轨迹索引| Records
    Web -->|当前跑步关联的定位证据| Raw
    Web -->|逐次核对写入| MCP
    Web -->|预览并逐次确认摘要| Flash[DeepSeek Flash]
    Use <--> Records[(用户私有标准库)]
    Use --> Review[报告与建议]
    Review --> Agent
    Devices[设备来源 / 用户授权桥接 / 文件] --> Adapter[来源适配器]
    Worker[定时任务或主动查询] --> Adapter
    Adapter --> Ingest[采集 / 去重 / 修订]
    Ingest --> Raw[(私有原始证据)]
    Ingest --> Records
    Raw --> Reader[只读活动上下文]
    Reader --> Use
    Ingest --> Changes[真实变化集]
    Changes --> Reports[确定性日报 / 周报与安全规则]
    Reports --> Inbox[本地通知箱]
    Inbox --> User
```

用户授权、数据源可访问性和本地调度器共同决定同步时效。设备上传云端与本地轮询分开执行。macOS 用户级任务需要登录会话以及可用网络。来源支持范围见[设备连接](device-connections.md)和[设备扩展](device-connection-expansion.md)。

## 3. 分层与依赖方向

| 层 | 允许依赖的产品代码 | 如何扩展 |
|---|---|---|
| `domain` | 领域内部 | 标准记录、运动名称、自动同步实体和领域规则，不连接数据库 |
| `ports` | 领域、其他端口 | 定义来源、记录仓库、事务、通知和模型服务契约 |
| `application` | 领域、端口、其他用例 | 通过注入的端口编排同步和分析，不导入 SQLite 驱动或具体适配器 |
| `adapters` | 实现端口，可复用应用用例 | 处理设备协议、SQLite、FIT 解码、通知和平台差异 |
| `interfaces` | 入口及运行时组装 | CLI、本机 Web、宿主能力入口和 MCP，各自负责输入输出与调用授权 |

`ports/ingestion.py` 和 `ports/automation.py` 用同一个事务类型参数连接两类仓库。自动同步仍要求同一数据库文件。租约校验、标准记录更新、当前记录 ID 投影和变化集共享事务，提交和回滚由存储适配器负责。用户目录布局由 `application/vault.py` 统一定义。旧模型及目录布局导入路径保留兼容导出。

### 3.1 单次复盘和周报

1. `performance/service.py` 按用户读取一次当前活动列表，选择目标活动后才读取其 FIT 上下文。列表只在本次调用内复用。详情和分段页通过 `CurrentRecordLookup` 按用户、类型、记录 ID 和当前状态查询。没有该端口的仓库回退到当前活动列表。
2. `activity_evidence.py` 规范化设备字段，分开内部时序证据和对外摘要。`segments.py` 负责设备分段和跨页相邻比较，`intervals.py` 负责时间对齐。详情最多展示 200 行分段和 12 个环境窗口，完整设备分段通过 `get_activity_segment_page` 逐页读取。不得用摘要行数代替来源总数。
3. `session_analysis.evaluate_execution` 结合 `session_type.py` 和 `session_history.py` 计算类型、执行判断和历史参照。周报只取执行摘要，按周选择活动时仍保留周前历史。存在计划时另查确认记录。
4. 完整复盘再运行适用的专项方法。有氧持续跑用 `aerobic_run.py` 和 `aerobic_history.py`，平行评价强度控制、过程稳定性和后程耐力维持。`session_report.py` 组装训练总结、身体状态、当前训练目标、详细数据分析、原因和未来建议。

新增训练类型时，先用合成样本定义识别条件、证据不足时的行为和预期输出。在 `session_type.py` 补识别规则，专项计算独立放在 `performance/` 下，由 `session_analysis.py` 调用。报告字段在 `session_report.py` 映射，场景 Skill 同步说明如何解读。只有引入新的外部输入或动作时才需要评估 MCP 契约变更。

### 3.2 对话与个人状态

用户从 Trimate Agent 发起请求。Agent 先识别意图，再按需组合产品 Skill；Skill 规定训练场景的方法、追问、工具编排、证据解释、缺口处理与输出验收。宿主适配将常驻 Agent 与场景方法转换为各平台支持的指令、Skill、Workflow 或 UI。Agent/Skill 与版本化工具契约共同构成产品对话能力，不以某个宿主的 Prompt 为唯一源码。目标共创、计划预览、用户确认、版本保存与复盘属于应用用例，领域层负责可行性和安全约束，个人资料与计划状态保存在用户私有库中。本机 Web 以 SQLite 只读事务查询当前有效记录。训练页使用全历史，模型请求沿用受限窗口和指标白名单。个人页按本地记录关联设备，身体数据页按记录类型与来源分开显示。地图以当前跑步版本与证据文件变化为更新依据，坐标只经本机会话接口提供。路线对照在本机计算，仅返回活动引用和几何比较摘要。

数据库按日期粗选，再按带偏移的实际时刻确定包含端点的起止范围。历史快照和当前记录使用同一比较方式，保留入库时的偏移，不重写历史资料。

「训练助手」按任务组织入口，依照 MCP 工具目录生成表单，在进程内复用同一分发入口。所有标记为写入的工具先生成限时确认凭据，正式确认还需对应的成功预览或当前候选，核对档案和版本后执行。具体决策见 [ADR 0012](adr/0012-always-on-training-partner-entry.md)。

Agent/Skill 产品资产应有稳定 ID、版本、适用场景、所需能力、输入缺口、输出要求与评测样例；宿主包声明所支持的版本和工具映射。模型负责理解与表达，工具负责读取真实状态和执行用例，领域规则负责确定性判断。宿主不支持原生 Skill 时，可用其 Agent 配置、工具描述或 Workflow 承载同一产品定义，但必须经过该宿主的工具调用和行为验收。任何模型都不能仅凭加载 Prompt 获得本地数据访问或写入权限。

MCP 工具现统一经宿主无关 facade 调用应用用例，不再通过 CLI 参数解析器分发。目标/计划草案与确认使用 Repository 端口和 SQLite 适配器，`TrainingPlanner.save` 已改为 Repository 端口类型。旧 CLI `plan-create` 仍直接生成并保存，是本机管理/兼容路径，不是 MCP 的计划确认流程。各工具的输出字段仍随能力而异；ADR 0007 所述统一结果 envelope 尚未落地。

成长决策由 `application/learn/decision.py` 根据当天报告构建可选训练方向；`adapters/storage/sqlite_growth.py` 保存用户私有的确认决策、可修订结果反馈和可撤回适应。Agent/Skill 负责呈现与追问，应用层负责证据绑定、样本门槛和版本，安全规则始终拥有覆盖权。该适应目前只影响低风险日的默认推荐，不自动修改已确认计划。见 [ADR 0011](adr/0011-evidence-bound-growth-decisions.md)。

## 4. 自动闭环的持久化实体

| 实体 | 当前职责 | 关键身份或状态 |
|---|---|---|
| `SyncSubscription` | 一个运动员、一个来源的轮询策略 | 来源、间隔、回看天数、通知模式、本地摘要小时、启用状态 |
| `SyncRun` | 一次到期、强制或恢复运行 | 稳定请求键、运行状态、所有者、租约 Token、到期时间 |
| `DataChangeSet` | 本批真正新增、替换或失效的记录 | 运行 ID、变化记录、受影响日期、冻结投影记录 ID |
| `AnalysisSnapshot` | 对冻结投影生成的不可变报告 | 变化集、周期、分析类型、算法版本、风险、冻结 JSON |
| `UserNotification` | Inbox 与外部投递状态 | 快照、策略版本、渠道、已读/已投递、尝试次数、下次尝试、投递租约 |

这些实体与标准记录保存在同一个 Profile SQLite 数据库中，因此运行状态不会依赖内存队列、模型对话或 `launchd` 进程是否一直存活。

## 5. 领取、租约与 fencing

自动运行采用至少一次处理，而不是声称无法验证的“恰好一次”。可靠性由原子领取、租约 fencing 和幂等副作用共同提供：

1. Worker 用 SQLite `BEGIN IMMEDIATE` 原子领取到期策略；同一来源存在运行中任务时不会并发领取第二个。
2. 领取生成所有者、随机租约 Token 和到期时间。长任务在接近到期时续租。
3. 写入标准记录、游标和变化集时使用 lease-fenced 事务；过期或已被接管的 Worker 不能提交。
4. 生成快照、通知和完成运行前再次校验同一租约。旧 Worker 的迟到写入会被拒绝。
5. 崩溃后，下一 Worker 可回收已过期的运行租约；若变化集或部分快照已经存在，则从持久化交接点继续，而不是重新制造副作用。

同步失败只影响本次运行；已有标准记录不被删除，下一配置间隔可再次轮询。通知投递另有独立短租约，避免多个 Worker 同时发送同一条消息。

## 6. 幂等身份与不可变投影

- 计划运行的请求键由运动员、来源和计划时间槽确定；`--force` 使用运动员、来源和当前分钟槽，因此同一分钟重试不会创建第二个强制请求。
- `DataChangeSet` 每个 `SyncRun` 最多一个；纯重复批次不创建变化集。
- `AnalysisSnapshot` 由变化集、报告周期、分析类型和算法版本唯一确定。
- `UserNotification` 由快照、通知策略版本和渠道唯一确定。
- 已存在对象再次写入时必须内容一致，否则报告幂等冲突，不会静默覆盖。

`DataChangeSet.projection_record_ids` 冻结变化发生时的“当前记录”集合。恢复或重算使用该投影，而不是读取后来已经变化的当前视图。`AnalysisSnapshot` 的报告 JSON 在模型层复制并冻结；算法升级产生新身份，不修改旧结论。

标准记录本身也保留版本链：更正记录通过 `supersedes_id` 指向旧版本，旧记录退出当前投影但仍作为历史存在。

## 7. 原始证据与事务边界

原始来源载荷按内容 SHA-256 存在 Profile 自己的 `raw/<source>/<hash-prefix>/<hash>.json` 下。标准记录的 Evidence 引用来源和哈希。

自动采集先在 Profile Raw 根目录下的隐藏 staging 目录准备文件，再在受租约保护的数据库事务中写入标准记录、游标和变化集。进入分析或崩溃恢复前，系统会：

- 验证变化记录及冻结投影所引用的原始对象存在；
- 重新计算文件哈希并与 Evidence 一致；
- 要求路径严格位于该运动员 Raw 根目录内；
- 在支持的平台使用目录文件描述符和 `O_NOFOLLOW`，拒绝符号链接逃逸。

原始证据缺失、被篡改或路径越界时，恢复会失败并留下可见运行状态，而不是基于不可验证输入继续分析。

## 8. 分析与通知

每个非空变化集按受影响日期生成确定性日报，并为最新受影响日期生成一份 7 天周报。分析使用 `ReportService` 和安全规则，不调用 AI 也能完成；AI Provider 仅用于用户显式请求的可选解释。

通知策略的当前行为：

- `actionable-digest`：中/高风险立即可投递，低/未知风险排到个人资料时区的下一指定小时；
- `all`：每个真实变化集立即创建一条通知；
- `off`：仍创建分析快照；新分析不创建通知。已有 Inbox/历史和待投递项保留，但当前来源为 `off` 时投递领取与发送会被抑制；重新启用后仍待投递的到期项可恢复投递。

投递 Worker 原子领取一条到期消息，并在调用外部 Sink 前续租。失败后按指数退避重新排期，最长一小时。成功使用 `delivered_at` 作为回执。系统提供至少一次外部投递：若 macOS 接受通知后进程在保存回执前崩溃，可能出现一次罕见重复；Inbox 和快照仍保持单一幂等身份。

## 9. 平台适配器

| 边界 | 当前实现 | 待实现 |
|---|---|---|
| 数据来源 | 佳明中国区与国际区轮询、文件导入、高驰试验性轮询、松拓/华米/华为/苹果授权桥接查询 | 高驰和桥接的真实账号验收、官方 Garmin 商业 OAuth/Push |
| 调度 | macOS 用户级 `launchd` | Windows Task Scheduler、Linux systemd、容器/托管调度 |
| 通知 | 本地 Inbox、macOS Notification Center | 邮件、移动推送、GPT/WorkBuddy/Coze 主动通知 |
| 交互与接入 | CLI、单人本机 Web、宿主能力目录、本地 stdio MCP、产品 Agent/Skill、DeepSeek Harness 与 WorkBuddy 安装适配 | 两个桌面宿主新用户实测、Coze 适配、外部 HTTP/OpenAPI、移动端 |
| AI | Provider 端口、本机 Web 逐次确认后直连 DeepSeek 解读 | 托管模型编排与宿主级授权体验 |

Garmin 中国区适配器使用本地缓存会话和非官方 Garmin Connect 接口，不是官方商业集成。佳明国际区适配器使用用户自建的官方 Personal API Key，Key 与短期令牌独立存于本机私有目录；Personal API 仅供个人自用。两个来源均声明 `read_only=True`、`supports_write=False` 和 `delivery_mode="poll"`。

## 10. 数据与研发边界

产品仓当前包含可构建的源码、SQLite Schema、迁移逻辑、合成 Fixture、测试、产品自有 Agent/Skill 定义和公开技术文档；跨模型真实对话行为评测仍待补充。已有资产可以独立构建和验证，源码采用 Apache-2.0 许可证并已公开在 GitHub；正式发行与用户环境仍待验收。Agent/Skill 中只存通用方法，不存个人资料、真实训练记录、Token 或模型密钥。

真实运行数据位于被 Git 忽略的保险库中：

```text
~/.athlete-growth/
├── config.toml
├── tokens/
├── profiles/<athlete-id>/
│   ├── raw/
│   ├── db/athlete.sqlite3
│   ├── derived/
│   ├── reports/
│   └── backups/
├── exports/
└── logs/
```

数据库、原始数据、Token、日志、导出和备份不进入产品 Git。定价、销售、Sprint、会议和私有调研属于独立的产品研发/运营过程；产品构建与运行不得依赖这些材料。本地评测输出放在 Git 忽略的 `outputs/` 中。可复现的合成输入放在 `tests/fixtures/`。

## 11. 安全和产品边界

- Garmin 密码和 MFA 只用于本机交互式登录，不进入普通命令参数；会话 Token 不交给 AI 宿主。
- `automation-status` 返回策略、运行、积压和最近分析的安全视图，不返回凭据、租约、原始载荷或本地路径。
- 删除、远程写回等敏感动作需要显式确认；各设备同步权限见来源适配器，读取授权不包含写回权限。
- 缺失主观 Check-in 不能被解释为“状态良好”。
- 确定性安全规则优先于 AI，AI 不得绕过规则。
- 产品不提供医疗诊断、治疗、处方、实时生命体征监控或紧急响应。

## 12. 验证策略

- 单元测试：领域模型、确定性分析、安全规则、通知摘要时区与 macOS 调度器。
- 契约测试：Garmin CN 只读边界和 AI Provider。
- 集成测试：SQLite 迁移、原子领取、并发 Worker、租约续期/接管、fencing、崩溃恢复、原始证据校验、投递重试与 CLI。
- 静态检查：Ruff、Pyright、`compileall`。
- 真实环境验收：由用户另行验证 Garmin 登录、网络、macOS 通知权限、`launchd` 安装和长期运行；仓库测试不能替代这些步骤。

### 本地回归

```sh
python -m unittest tests.contract.test_architecture
python -m unittest discover -s tests -q
ruff check .
pyright src
python scripts/check_product_contract.py
```

`tests/contract/test_architecture.py` 检查静态导入，包括相对导入和仅用于类型检查的导入。领域、端口和应用层不能直接依赖 SQLite 驱动。单次训练计算模块只依赖领域与同目录的计算代码，仓库和上下文读取留在应用服务入口。动态加载和真实客户端行为仍需集成验证。
