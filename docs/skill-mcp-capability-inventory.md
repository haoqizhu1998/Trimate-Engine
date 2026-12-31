# Trimate 当前分工评审与 Skill / MCP 明细

V1.22.0 随包引擎 0.23.0、Agent 1.22.0、能力契约 1.28；V1.19.0 的能力契约为 1.26，更新后需重载宿主。本清单依据当前源码生成，不代表每个宿主已重载、设备已连接或真实账号已验收。

## 结论与分工

整体结构合理，已经具备“常驻 Agent 组织任务、Skill 定义服务方法、应用/领域引擎执行、MCP 提供调用接口、适配器连接数据”的分工。当前有 17 个 Skill、74 个 MCP 工具；51 个声明为业务只读，23 个会创建草案、写状态或启动执行。Skill 的 required_tools 全部存在，能力目录与实际工具集合一致，没有缺项或悬空名称。

本轮已执行下述修正；验证使用合成档案，没有读取用户私有库。真实账号、手机和模型宿主对话仍需单独验收。

| 层 | 当前位置 | 应承担的责任 |
|---|---|---|
| 常驻 Agent | `experience/agent.md` | 理解意图、组合场景、检查工具可用性、组织对话与解释。 |
| 场景 Skill | `experience/skills/` | 训练方法、证据要求、解释边界、沟通流程与输出结构。 |
| 应用与领域引擎 | `src/athlete_growth/application/`、`domain/` | 可验证计算、校验、规则、业务流程、预览确认与状态变化。 |
| 宿主接口与 MCP | `src/athlete_growth/interfaces/host/`、`interfaces/mcp/` | 参数校验、调用用例、暴露版本化工具与呈现结果。 |
| 适配器与私有库 | `src/athlete_growth/adapters/`、用户私有目录 | 外部登录、API/桥接、存储和本机调度；用户凭据与数据不进入产品仓。 |

## 修正结果与保留边界

| 项目 | 当前结果 | 保留边界 |
|---|---|---|
| Skill 执行边界 | 训练记忆改为预览→确认→工具保存结果；删除直接写旧表指令，只解释已实现趋势。 | 手动记录不自动完成课表或解除安全限制。 |
| 目标与计划分工 | 目标 Skill 管目标与计划影响；排课方法统一交给 training-plan，移除双练不支持的旧说明。 | 多周只确认首周，未来方向待复核。 |
| 规则权威 | Agent 加载共享方法执行契约；风险 Skill 和补给输出引用工具结果或保留未知。 | 方法中的经验范围不等于新增已实现算法。 |
| 查询与分析分层 | 主动查询编排下沉为应用用例；SQLite 事务由写入适配器负责；FIT 证据通过读取端口注入单次分析、周报和计划复核。 | 历史自动化/入库模块仍存在具体 SQLite 事务耦合，未重写所有存储抽象。 |
| 工具定义一致性 | Schema 集中到 registry.py；目录、依赖和声明版本检查；宿主包自动导出 tool-catalog.json。 | 名称与版本检查不能证明模型真实行为正确。 |
| 运行与设备状态 | 新增运行版本/工具清单及按需查询/后台策略分别报告；查询失败保留最后成功时间。 | 不联网验证当前设备授权，不证明宿主已加载指令。 |
| 验收 | 扩展合成回归与真实宿主验收案例。 | GPT/Codex、WorkBuddy、Coze 和真实账号仍须分别实测。 |

## Skill 明细（17 个）

下列“能力”指已接工具的实际范围。所有用户目标、计划、Check-in、执行反馈与适应的正式写入仍受确认流程约束。

| Skill | 名称 / 版本 | 负责的方法与场景 | 当前边界或待修问题 |
|---|---|---|---|
| [`athlete-onboarding`](../experience/skills/athlete-onboarding/SKILL.md) | 新手引导 / 0.2.0 | 检查档案、连接和数据质量，指引第一次使用。 | 引导可用；安装、设备登录和信任仍由本机流程完成。 |
| [`endurance-athlete-assessment`](../experience/skills/endurance-athlete-assessment/SKILL.md) | 基础运动画像 / 0.4.0 | 渐进了解主项、基础水平、训练时间与目标；读取专项测试参考。 | 缺少独立的完整运动员画像快照保存工具。 |
| [`athlete-goal-plan`](../experience/skills/athlete-goal-plan/SKILL.md) | 目标共创与计划衔接 / 0.8.0 | 把用户想法变成目标，管理新增、替换、删除，并衔接计划。 | 目标变更不自动批准新课表；后续排课组合 training-plan。 |
| [`training-plan`](../experience/skills/training-plan/SKILL.md) | 训练计划制定与调整 / 1.19.0 | 依据目标、历史训练、时间、偏好和状态制定七天草案；支持双练、砖课及距离或时间目标。 | 独立日历按周展示全周期展望和实际反馈，未来周仍需复核。 |
| [`workout-feedback`](../experience/skills/workout-feedback/SKILL.md) | 单次与昨日训练分析 / 1.7.1 | 识别可观察课型，读取所有已存圈段，结合身体、目标、计划和环境解释。 | 高级指标、分项关联和精确环境对齐仍有缺口；不能从描述变化直接判因果。 |
| [`athlete-daily-review`](../experience/skills/athlete-daily-review/SKILL.md) | 今日训练与身体复盘 / 0.5.0 | 按训练总结、身体状态、目标、详细数据、原因、未来建议组织日报。 | 今日怎么练需组合决策教练；日报不是自动完成的训练处方。 |
| [`weekly-review`](../experience/skills/weekly-review/SKILL.md) | 周训练复盘 / 0.4.0 | 汇总逐活动执行、已确认课表完成状态和下周调整依据。 | 未确认的活动匹配不算完成；需组合计划 Skill 才能修改下一周。 |
| [`body-assessment`](../experience/skills/body-assessment/SKILL.md) | 身体与近期训练状态 / 1.2.0 | 解释睡眠、HRV、静息心率、主观感受及六周分项目训练暴露。 | 训练量变化不等于体能变化；没有完整结构化评估保存工具。 |
| [`training-load`](../experience/skills/training-load/SKILL.md) | 训练负荷分析 / 0.2.0 | 按项目和计分方法比较训练量、设备负荷与主观负荷。 | 不统一混算设备分数和 RPE，不以比值单独判断伤病或加量。 |
| [`athlete-recovery`](../experience/skills/athlete-recovery/SKILL.md) | 恢复与复训 / 0.2.0 | 收集主观 Check-in，核对活动中、活动后和次日反应，给出复训评估。 | 依赖用户自述；不是医疗诊断，不按固定百分比自动推进复训。 |
| [`injury-risk`](../experience/skills/injury-risk/SKILL.md) | 疼痛与风险信号识别 / 0.4.0 | 识别不适与需要停止进阶的信号，组织追问及就医建议。 | 与恢复、身体评估有交集；硬规则应以引擎结果为准。 |
| [`athlete-decision-coach`](../experience/skills/athlete-decision-coach/SKILL.md) | 个体成长与训练决策 / 0.3.0 | 读取成长画像，预览今日训练方向，记录反馈，提出候选适应。 | 适应需确认；当前属于有界建议调整，不是模型权重自训练，也不自动改课。 |
| [`training-nutrition-coach`](../experience/skills/training-nutrition-coach/SKILL.md) | 训练与比赛补给 / 0.3.1 | 解释碳水练习参考，按批准课次或完整砖课核对补给及可取用机会。 | 没有饮食日志、能量账本、餐单保存；饮水和钠使用用户已演练数值。 |
| [`athlete-race-strategy`](../experience/skills/athlete-race-strategy/SKILL.md) | 比赛策略 / 0.3.0 | 组织赛事目标、赛道条件及跑骑泳和换项的执行安排。 | 单项跑步策略与多项目分段核算是不同工具；尚无可靠成绩预测和官方赛事验证。 |
| [`periodic-training-summary`](../experience/skills/periodic-training-summary/SKILL.md) | 周期成果与分享 / 0.1.0 | 按周、四周、月、季、年汇总真实训练，生成分享海报。 | 海报来自已有记录；没有证据时不宣称个人纪录或计划完成率。 |
| [`running-form-analysis`](../experience/skills/running-form-analysis/SKILL.md) | 跑姿视频分析 / 1.1.0 | 组织本机视频暂存、异步姿态分析、结果解释和证据帧查看。 | 需额外视觉环境与姿态模型；聊天附件不能直接充当已暂存任务。 |
| [`training-memory`](../experience/skills/training-memory/SKILL.md) | 训练与状态记录 / 0.3.0 | 把用户明确提供的训练、身体、目标笔记、偏好转成可确认记录。 | 严格按预览确认保存；仅解释实际返回的重复疼痛和连续疲劳信号。 |

## MCP 工具明细（74 个）

这是一个 Trimate 本地 MCP 服务提供的 74 个工具，不是 74 个独立 MCP 服务。工具负责调用产品用例，训练算法并不因通过 MCP 暴露就归属于协议。

“只读”指不改变正式业务状态，可能生成临时预览或海报。“写草案”会保存待确认内容，并不代表目标或计划已生效。工具名含 preview 不保证完全不写库，应看实际契约。表中参数只列必填项，完整可选项以运行工具 Schema 为准。

### 方法知识（1 个）

| 工具 | 说明 | 必填参数 | 执行性质 |
|---|---|---|---|
| `get_method_context` | 从产品自有白名单组装完整方法引用；无须个人档案，返回来源、行号、摘要、预算与缺口。详见[方法检索](method-knowledge-retrieval.md)。 | `query` | 只读；不读写个人数据 |

### 引导、数据与连接（10 个）

| 工具 | 说明 | 必填参数 | 执行性质 |
|---|---|---|---|
| `get_runtime_status` | 读取实际运行的引擎、Agent、能力契约与工具列表；不证明宿主指令已加载。 | 无 | 只读/计算 |
| `get_device_connection_status` | 分别读取最后主动查询结果与后台策略；保留最后成功时间，不联网验证授权。 | 无 | 只读/计算 |
| `get_capability_catalog` | 读取产品能力目录与本机专用操作。 | 无；可有可选参数 | 只读/计算 |
| `get_onboarding_status` | 检查档案、首次同步、数据可用状态并返回下一步。 | 无；可有可选参数 | 只读/计算 |
| `get_profile_summary` | 读取姓名、时区、单位和档案建立时间，不返回私有库路径。 | 无；可有可选参数 | 只读/计算 |
| `get_sync_status` | 读取后台同步策略、最近运行、错误和待分析状态；不是所有按需桥接的实时登录检查。 | 无；可有可选参数 | 只读/计算 |
| `get_data_quality` | 检查标准记录质量、缺口与有限的质量发现。 | 无；可有可选参数 | 只读/计算 |
| `list_activities` | 按日期、今日/昨日及条数限制查询活动摘要。 | 无；可有可选参数 | 只读/计算 |
| `run_sync_now` | 立即运行已配置设备策略的一次同步、分析和通知处理。 | 无；可有可选参数 | 写入/执行；需用户相应授权 |
| `query_device_source` | 主动查询已授权的松拓、华米、华为或苹果桥接，校验并去重入库；每次最多 31 天。 | `source`、`start_date`、`end_date` | 写入/执行；需用户相应授权 |

### 报告、单次分析与专项基准（11 个）

| 工具 | 说明 | 必填参数 | 执行性质 |
|---|---|---|---|
| `get_today_report` | 读取指定日期的训练、身体和安全结果，包括可用的夜间 HRV 与睡眠上下文。 | 无；可有可选参数 | 只读/计算 |
| `get_weekly_report` | 读取七天汇总、活动课型、执行趋势与已确认计划覆盖。 | 无；可有可选参数 | 只读/计算 |
| `get_activity_detail` | 读取一条本人活动及有界圈段、可用的 FIT 坡度和设备温度上下文。 | `record_id` | 只读/计算 |
| `analyze_session` | 生成单次训练的六栏报告材料、自动课型与执行证据；高级缺失指标不计算。 | `record_id` | 只读/计算 |
| `get_activity_segment_page` | 分页读取每条已存设备圈段、原始序号、指标及描述性相邻变化。 | `record_id` | 只读/计算 |
| `get_sport_baseline` | 汇总某项目已观察到的历史基础，不把中位数当阈值。 | `sport` | 只读/计算 |
| `get_sport_calibration` | 读取已确认跑步测试、骑行 FTP 或游泳 CSS 等专项参考、日期和来源。 | `sport` | 只读/计算 |
| `preview_sport_calibration` | 校验并预览用户提供的专项测试参考与宽区间。 | `sport`、`value`、`tested_on`、`protocol` | 只读/计算 |
| `confirm_sport_calibration` | 核对预览哈希后保存用户确认的专项参考。 | `sport`、`value`、`tested_on`、`protocol`、`preview_hash` | 写入/执行；需用户相应授权 |
| `get_training_load_context` | 按项目和计分方法比较近期训练负荷，不预测伤病。 | 无；可有可选参数 | 只读/计算 |
| `get_sport_progress_context` | 读取六个七天窗口的分项目训练暴露，不直接推断能力进步。 | 无；可有可选参数 | 只读/计算 |

### 目标管理（6 个）

| 工具 | 说明 | 必填参数 | 执行性质 |
|---|---|---|---|
| `list_goals` | 列出已保存运动、身体、赛事目标及冲突。 | 无；可有可选参数 | 只读/计算 |
| `list_open_planning_drafts` | 读取尚未完成的目标和计划草案。 | 无；可有可选参数 | 只读/计算 |
| `propose_goal` | 根据用户想法创建或修改目标草案。 | 无；可有可选参数 | 写草案 |
| `confirm_goal` | 确认指定草案版本，保存有效目标。 | `proposal_id`、`revision` | 写入/执行；需用户相应授权 |
| `preview_goal_change` | 生成替换或删除目标的预览，显示受影响计划；保存预览草案。 | `action`、`goal_id`、`reason` | 写草案 |
| `confirm_goal_change` | 执行用户确认的目标替换或删除，使相关计划待复核。 | `preview_id`、`revision` | 写入/执行；需用户相应授权 |

### 训练计划与执行闭环（14 个）

| 工具 | 说明 | 必填参数 | 执行性质 |
|---|---|---|---|
| `list_training_plans` | 读取已保存计划及版本。 | 无；可有可选参数 | 只读/计算 |
| `preview_plan` | 生成并保存七天计划预览；可接收双练、砖课、距离或时间目标。 | `goal_id`、`start_date` | 写草案 |
| `get_season` | 按周查看日历、依据、赛事预算和当前版本。 | 无 | 只读 |
| `preview_season` | 预览生成、修改、反馈、减量与撤销。 | `request` | 只读 |
| `confirm_season` | 确认原请求和预览摘要，保存独立日历版本。 | `request`、`preview_hash` | 明确确认后写入 |
| `preview_plan_blocks` | 生成 2–12 周重点预测；仅首个七天形成可确认计划草案。 | `goal_id`、`start_date`、`weeks` | 写草案 |
| `review_plan` | 依据目标、期限、偏好和新活动复核已有计划，不修改计划。 | `plan_id` | 只读/计算 |
| `preview_plan_update` | 依据当前证据和原约束生成下一版七天草案。 | `plan_id` | 写草案 |
| `preview_plan_adjustment` | 预览同周跳过、缩短、低强度替代或挪动单课。 | `plan_id`、`session_id`、`action`、`reason` | 写草案 |
| `confirm_plan` | 核对草案版本和新鲜度后批准计划；旧预览可能失效。 | `preview_id`、`revision` | 写入/执行；需用户相应授权 |
| `compare_plan_actual` | 比较指定计划课与活动的日期、项目、时长和距离；不自动认定完成。 | `plan_id`、`session_id`、`activity_id` | 只读/计算 |
| `list_plan_execution` | 读取已确认反馈及同日/相邻日活动候选、未匹配活动。 | `plan_id` | 只读/计算 |
| `preview_plan_execution` | 预览用户提供的完成状态、活动关联、RPE、疼痛和原因。 | `plan_id`、`session_id`、`status` | 只读/计算 |
| `confirm_plan_execution` | 保存用户核对并确认的课次执行反馈。 | `plan_id`、`session_id`、`status`、`preview_hash` | 写入/执行；需用户相应授权 |

### Check-in 与恢复（4 个）

| 工具 | 说明 | 必填参数 | 执行性质 |
|---|---|---|---|
| `get_recent_check_ins` | 读取近期主观疲劳、酸痛、疼痛和恢复记录。 | 无；可有可选参数 | 只读/计算 |
| `preview_check_in` | 校验并预览主观 Check-in，不写入。 | `occurred_at`、`fatigue`、`soreness`、`pain`、`mood`、`motivation`、`illness` | 只读/计算 |
| `confirm_check_in` | 核对字段和预览哈希，保存用户确认的 Check-in。 | `occurred_at`、`fatigue`、`soreness`、`pain`、`mood`、`motivation`、`illness`、`preview_hash` | 写入/执行；需用户相应授权 |
| `assess_return_to_training` | 依据用户症状和活动中/后、次日反应进行非诊断性复训评估。 | `body_area`、`started_on`、`pain`、`swelling`、`normal_daily_function`、`stable_days` | 只读/计算 |

### 训练记忆与个人偏好（6 个）

| 工具 | 说明 | 必填参数 | 执行性质 |
|---|---|---|---|
| `preview_training_memory` | 预览手动训练、身体状态、目标笔记或偏好笔记。 | `kind`、`occurred_at`、`fields` | 只读/计算 |
| `confirm_training_memory` | 确认后保存相同字段的手动记录，并返回已实现的重复疼痛/连续疲劳趋势信号。 | `kind`、`occurred_at`、`fields`、`preview_hash` | 写入/执行；需用户相应授权 |
| `list_training_memory` | 查询近期已保存的手动训练、身体观察及上下文笔记。 | 无；可有可选参数 | 只读/计算 |
| `get_training_preferences` | 读取已确认结构化排课偏好、来源与版本。 | 无；可有可选参数 | 只读/计算 |
| `preview_training_preferences` | 预览偏好变更，支持用 null 清除字段。 | `changes` | 只读/计算 |
| `confirm_training_preferences` | 保存用户确认的偏好变更。 | `changes`、`preview_hash` | 写入/执行；需用户相应授权 |

### 成长画像与训练决策（9 个）

| 工具 | 说明 | 必填参数 | 执行性质 |
|---|---|---|---|
| `list_growth_history` | 读取有界的已存反馈和里程碑。 | 无；可有可选参数 | 只读/计算 |
| `analyze_response_samples` | 对用户提供的 3–100 组样本计算描述性相关，不推断因果。 | `stimulus_name`、`outcome_name`、`samples` | 只读/计算 |
| `get_growth_profile` | 读取 90 天决策反应画像及候选适应；候选不等于已启用。 | 无；可有可选参数 | 只读/计算 |
| `preview_training_decision` | 结合当天报告、有效适应与课表，预览常规、轻松或暂停等允许选项。 | 无；可有可选参数 | 只读/计算 |
| `confirm_training_decision` | 保存用户明确选择的当前有效决策；不改课表。 | `preview_hash`、`selected_option` | 写入/执行；需用户相应授权 |
| `list_training_decisions` | 读取近期决策日志和用户反馈。 | 无；可有可选参数 | 只读/计算 |
| `record_decision_outcome` | 记录用户提供的决策执行结果和感受；修改需版本校验。 | `decision_id`、`expected_revision`、`completed`、`effect` | 写入/执行；需用户相应授权 |
| `confirm_growth_adaptation` | 确认后启用有证据的低风险建议适应；不改安全规则和训练计划。 | `adaptation_id` | 写入/执行；需用户相应授权 |
| `revoke_growth_adaptation` | 按用户要求停用当前适应，保留历史。 | 无；可有可选参数 | 写入/执行；需用户相应授权 |

### 营养补给与比赛策略（5 个）

| 工具 | 说明 | 必填参数 | 执行性质 |
|---|---|---|---|
| `preview_fueling_plan` | 按时长等输入生成一般碳水练习参考；饮水/钠仅显示用户已演练量。 | `weight_kg`、`duration_min`、`intensity`、`is_race` | 只读/计算 |
| `preview_planned_fueling` | 读取最新批准课次或完整砖课和近期体重，生成只读补给参考。 | `plan_id`、`session_id` | 只读/计算 |
| `preview_fueling_logistics` | 核算用户已演练碳水速率、单份含量、份数与补给机会是否匹配。 | `duration_min`、`declared_tested_carbs_g_per_hour`、`carbs_per_serving_g`、`available_servings`、`opportunity_times_min` | 只读/计算 |
| `preview_race_strategy` | 依据用户提供的赛事资料预览跑步配速策略；此工具只支持跑步。 | `sport`、`event_name`、`event_date`、`distance_km`、`target_finish_min` | 只读/计算 |
| `preview_race_segments` | 核算用户给定跑骑泳及铁三分项与换项目标、累计时间和可选补给机会。 | `event_name`、`event_date`、`sport`、`segments` | 只读/计算 |

### 周期总结与跑姿视频（6 个）

| 工具 | 说明 | 必填参数 | 执行性质 |
|---|---|---|---|
| `get_periodic_training_summary` | 按周、四周、月、季度或年度汇总已有真实记录。 | `cycle_type` | 只读/计算 |
| `render_periodic_training_poster` | 生成基于周期汇总的 PNG 海报，返回图片而非私有路径。 | `cycle_type` | 只读/计算 |
| `get_running_form_runtime` | 检查本机跑姿依赖和姿态模型是否就绪。 | 无；可有可选参数 | 只读/计算 |
| `start_running_form_analysis` | 以已暂存视频的任务 ID 启动异步本机分析。 | `job_id` | 写入/执行；需用户相应授权 |
| `get_running_form_job` | 查询该用户任务状态和完成后的分析结果。 | `job_id` | 只读/计算 |
| `get_running_form_contact_sheet` | 返回已完成分析中带标注的关键证据帧。 | `job_id` | 只读/计算 |

### 通知（2 个）

| 工具 | 说明 | 必填参数 | 执行性质 |
|---|---|---|---|
| `list_notifications` | 读取本地 Inbox 中未读分析通知。 | 无；可有可选参数 | 只读/计算 |
| `mark_notification_read` | 按用户要求将一条通知标为已读。 | `notification_id` | 写入/执行；需用户相应授权 |

## Skill 与工具的对应关系

多个 Skill 可以复用同一工具；一个 Skill 通常组合多个工具。下列依赖直接来自 manifest，不把文档中提及但未登记的操作算成已绑定能力。

- **新手引导**（`athlete-onboarding`）：`get_runtime_status`、`get_device_connection_status`、`get_capability_catalog`、`get_onboarding_status`、`get_profile_summary`、`get_sync_status`、`get_data_quality`。
- **基础运动画像**（`endurance-athlete-assessment`）：`get_profile_summary`、`list_goals`、`get_sport_baseline`、`get_sport_calibration`、`preview_sport_calibration`、`confirm_sport_calibration`。
- **目标共创与计划衔接**（`athlete-goal-plan`）：`get_sync_status`、`get_data_quality`、`get_today_report`、`list_goals`、`list_open_planning_drafts`、`propose_goal`、`confirm_goal`、`preview_goal_change`、`confirm_goal_change`、`list_training_plans`、`review_plan`。
- **训练计划制定与调整**（`training-plan`）：`get_season`、`preview_season`、`confirm_season`、`get_sync_status`、`get_activity_segment_page`、`review_plan`、`get_today_report`、`get_training_load_context`、`get_sport_calibration`、`list_plan_execution`、`list_goals`、`get_training_preferences`、`list_training_memory`、`preview_plan`、`preview_plan_blocks`、`preview_plan_adjustment`、`preview_plan_update`、`confirm_plan`、`list_training_plans`。
- **单次与昨日训练分析**（`workout-feedback`）：`get_sync_status`、`list_activities`、`get_activity_detail`、`analyze_session`、`get_activity_segment_page`、`get_recent_check_ins`、`get_today_report`、`list_goals`、`compare_plan_actual`、`list_plan_execution`、`preview_plan_execution`、`confirm_plan_execution`、`list_training_plans`。
- **今日训练与身体复盘**（`athlete-daily-review`）：`get_sync_status`、`get_today_report`、`get_weekly_report`、`list_goals`、`list_training_plans`、`list_activities`、`list_notifications`、`preview_training_decision`。
- **周训练复盘**（`weekly-review`）：`get_weekly_report`、`get_training_load_context`、`get_sport_calibration`、`list_plan_execution`、`get_recent_check_ins`、`list_training_plans`。
- **身体与近期训练状态**（`body-assessment`）：`get_sync_status`、`get_data_quality`、`get_today_report`、`get_recent_check_ins`、`get_training_load_context`、`get_sport_progress_context`、`get_sport_baseline`、`get_sport_calibration`。
- **训练负荷分析**（`training-load`）：`get_sync_status`、`get_training_load_context`、`get_sport_progress_context`、`get_recent_check_ins`、`get_today_report`。
- **恢复与复训**（`athlete-recovery`）：`get_today_report`、`assess_return_to_training`、`preview_check_in`、`confirm_check_in`。
- **疼痛与风险信号识别**（`injury-risk`）：`get_today_report`、`assess_return_to_training`。
- **个体成长与训练决策**（`athlete-decision-coach`）：`get_today_report`、`get_growth_profile`、`preview_training_decision`、`preview_plan_adjustment`、`preview_plan_update`、`confirm_training_decision`、`list_training_decisions`、`record_decision_outcome`、`confirm_growth_adaptation`、`revoke_growth_adaptation`。
- **训练与比赛补给**（`training-nutrition-coach`）：`get_today_report`、`list_training_plans`、`preview_planned_fueling`、`preview_fueling_plan`、`preview_fueling_logistics`。
- **比赛策略**（`athlete-race-strategy`）：`preview_race_strategy`、`preview_race_segments`、`get_today_report`、`list_goals`。
- **周期成果与分享**（`periodic-training-summary`）：`get_periodic_training_summary`、`render_periodic_training_poster`。
- **跑姿视频分析**（`running-form-analysis`）：`get_running_form_runtime`、`start_running_form_analysis`、`get_running_form_job`、`get_running_form_contact_sheet`。
- **训练与状态记录**（`training-memory`）：`preview_training_memory`、`confirm_training_memory`、`list_training_memory`。

## 本机专用操作与设备边界

- 设备登录、凭据输入、连接器安装、后台任务安装/卸载、文件导入、备份恢复与删除档案主要通过本机 CLI；当前不能全当作 MCP 对话工具。
- 佳明中国/国际区有轮询实现；高驰为官方 MCP 查询加本机试验性同步。松拓、华米、华为、苹果健康都有按需查询入库入口，但新桥接仍待真实账号或设备验收。华米另可选后台轮询；苹果主动路径目前要求 iPhone 与 Mac。
- query_device_source 负责查询并入库，成功后可继续调用报告工具；目前该用例没有直接复用后台循环的分析快照和通知生成流程。不得将按需入库成功说成后台分析通知已经完成。
- 高级运动指标仍有明确缺口，包括部分 GAP、NP/IF/VI、解耦、SWOLF 等；应以实际分析结果为准。完整多周专项逐日处方、饮食日志与长期餐单、独立 Web/App、多用户托管和 Coze 适配尚未完成。

## 核查来源

- [常驻 Agent](../experience/agent.md)、[Skill 清单与依赖](../experience/manifest.json)、[执行契约](../experience/host-contract.md)。
- [能力领域目录](../src/athlete_growth/interfaces/host/catalog.py)、[MCP server](../src/athlete_growth/interfaces/mcp/server.py)、[统一工具注册表](../src/athlete_growth/interfaces/mcp/registry.py)、[扩展工具分发](../src/athlete_growth/interfaces/mcp/capabilities.py)。
- [查询入库用例](../src/athlete_growth/application/ingest/query.py)、[查询事务适配器](../src/athlete_growth/adapters/storage/device_queries.py)、[训练记忆实际实现](../src/athlete_growth/application/memory.py)、[计划引擎](../src/athlete_growth/application/plan/service.py)、[单次训练分析](../src/athlete_growth/application/performance/service.py)。
