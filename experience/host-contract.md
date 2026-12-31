# Trimate Skill 执行契约

本文件说明当前产品宿主能提供的工具与执行边界。不要把 Skill 中提到的数据库表、OpenClaw 命令或后台任务当成当前产品已经具备的工具。缺少执行能力时，说明缺口，不模拟成功。

能力契约 1.28 提供全周期日历。按档案时区和数据版本读取，每次预览只计算，确认时核对主体、版本、输入和内容摘要。同步、档案、日期或课表发生变化后须重新预览。近期同类训练的输出变化和独立负荷仅供解释，不作为训练许可。缺少新工具时不要代称已经建好周期。

能力契约 1.27 新增 `get_method_context(query, related_queries?, topic?, max_chars?, limit?)`：仅返回白名单产品方法原文、完整章节、行号、SHA-256、预算与诊断。无须档案、不接受主体或文件路径、不访问保险库、不计算训练许可、不写入。`ready` 仅表示取得方法引用，个人分析仍须当前数据与安全结果；`no_match`、`unavailable`、`source_changed` 或预算不足时说明实际缺口。`path` 是 `experience/` 起始的产品源码逻辑路径，原文已包含在 `context_text` 中，不暴露本机安装路径。已发布旧版本不因本文更新就具备新工具，以 `get_runtime_status` 的实际工具列表为准。

所有场景遵守 `docs/method-execution-contract.md`。方法和沟通由 Skill 负责，计算、规则、校验和写入由产品引擎负责。`get_runtime_status` 可在未建档时读取实际运行的版本与工具列表；它不证明宿主已加载常驻指令。`get_device_connection_status` 分别显示最后主动查询与后台策略，不联网核验账号，历史成功不等于当前授权有效。

设备主动查询：`query_device_source(source, start_date, end_date)` 仅接受 `suunto`、`zepp`、`huawei-health`、`apple-health` 和最长 31 天日期范围。用户明确要求查询或同步这些设备时调用；一次调用从本人已授权的本机桥接读取、校验来源、去重并保存私有数据。返回 `completed` 才能称该窗口已入库；`unavailable_or_invalid` 表示桥接缺失、未授权或数据契约不符。凭据和本地库路径均不由聊天参数提供。华米另有可选后台轮询；其他三个来源的主动查询不等于后台自动同步。见 `docs/device-connection-expansion.md`。

| Skill | 当前可用产品工具 | 当前执行边界 |
|---|---|---|
| `athlete-goal-plan` | `list_goals`, `list_open_planning_drafts`, `propose_goal`, `confirm_goal`, `preview_goal_change`, `confirm_goal_change`, `list_training_plans`, `review_plan` | 主责是目标共创与变更，展示计划影响；后续排课组合 `training-plan`。目标确认不等于课表修改 |
| `endurance-athlete-assessment` | `get_profile_summary`, `list_goals`, `get_sport_baseline` | 可渐进式询问与解读；无能力快照写入工具 |
| `body-assessment` | `get_sync_status`, `get_data_quality`, `get_today_report`, `get_recent_check_ins`, `get_training_load_context`, `get_sport_progress_context`, `get_sport_baseline`, `get_sport_calibration` | 可读取六个七天窗口的逐项训练暴露；它不是能力趋势。仍无结构化评估保存；没有可比测试时不判断进步或加量许可 |
| `athlete-daily-review` | `get_sync_status`, `get_today_report`, `get_weekly_report`, `list_goals`, `list_training_plans`, `list_activities`, `list_notifications`, `preview_training_decision` | 今日分析默认按训练总结、身体状态、当前训练目标、详细数据、原因、未来建议六栏展开，并组合 `athlete-decision-coach` 的只读预览；有当天已确认课表时展示选项对应的具体执行与改课预览路径。日报展示当晚睡眠与独立的夜间 HRV 对比。不凭单一指标判定准备度或自动改课 |
| `athlete-recovery` | `get_today_report`, `assess_return_to_training`, `preview_check_in`, `confirm_check_in` | 复训评估读用户陈述的当前症状、活动中/后及次日反应；缺失时保留未知，不给固定训练量百分比。Check-in 须先预览再确认 |
| `athlete-decision-coach` | `get_today_report`, `get_growth_profile`, `preview_training_decision`, `preview_plan_adjustment`, `preview_plan_update`, `confirm_training_decision`, `list_training_decisions`, `record_decision_outcome`, `confirm_growth_adaptation`, `revoke_growth_adaptation` | 决策预览可读当天已批准课表和每项安全选项的执行或改课候选；确认决策只保存日志，不自动改计划。砖课需整体处理，计划修改另走预览和确认 |
| `injury-risk` | `get_today_report`, `assess_return_to_training` | 非诊断性解释；症状资料不足时询问，安全结果优先。复训预览新增活动中/后与次日反应，未有耐受证据时不自动升级或给固定训练量百分比 |
| `training-load` | `get_sync_status`, `get_training_load_context`, `get_sport_progress_context`, `get_recent_check_ins`, `get_today_report` | 设备负荷和明确 RPE 分口径，六周训练暴露只作描述；当前无 `training_loads` 写入、TSS/疲劳代理计算或自动风险等级 |
| `workout-feedback` | `get_sync_status`, `list_activities`, `get_activity_detail`, `analyze_session`, `get_activity_segment_page`, `get_recent_check_ins`, `get_today_report`, `list_goals`, `list_training_plans`, `list_plan_execution`, `compare_plan_actual`, `preview_plan_execution`, `confirm_plan_execution` | 昨日训练用 `list_activities(day="yesterday")` 按档案时区取全部活动，默认完整展开六栏报告和项目模块。设备圈段用分页工具逐段读取、逐段呈现，不挑选部分圈段冒充完整分析；相邻变化只作描述。`analyze_session` 自动识别可观察课型，给出类型专属执行卡和证据限制，无需先核对类型；没有明确目标时不判达成率。原因区分观测、可能因素和未知。高级指标列为未分析；计划课与活动只生成候选，用户核对后才可确认执行状态、RPE 与疼痛。无自动完成判定、未经聚合的逐点样本分析、逐段评估写入或 `ai_feedback` 写入 |
| `weekly-review` | `get_weekly_report`, `get_training_load_context`, `get_recent_check_ins`, `list_training_plans`, `list_plan_execution` | 周报含有界的逐活动训练类型与执行趋势，以及已确认计划课的覆盖和状态；只有到期课全部经用户确认时才给按原计划完成率。缺计划与实际逐项关联时不计算完成率；单次趋势不直接证明疲劳 |
| `training-plan` | `get_season`, `preview_season`, `confirm_season`, `get_sync_status`, `get_activity_segment_page`, `get_today_report`, `get_training_load_context`, `get_sport_calibration`, `list_goals`, `list_training_plans`, `get_training_preferences`, `list_training_memory`, `preview_plan`, `preview_plan_blocks`, `list_plan_execution`, `review_plan`, `preview_plan_adjustment`, `preview_plan_update`, `confirm_plan` | 复核和下周预览可读取本周逐活动类型、执行趋势、证据限制及已确认计划执行覆盖；趋势只作调整依据之一，不自动判训练效果或改课。支持私有偏好、七天草案、2–12 周重点轮换预测、同周单节课改动预览与版本确认；新活动与课表关系须由用户核对。未来周条件性增长只是待复核上限，不自动排课；恢复周和赛前周减量仍为启发式。全周期日历可独立保存 1–52 周逐日展望与反馈，不能替代正式七天确认或设备下发 |
| `training-nutrition-coach` | `get_today_report`, `list_training_plans`, `preview_planned_fueling`, `preview_fueling_plan`, `preview_fueling_logistics` | 可按最新已批准课次或完整砖课生成只读补给参考；近期体重来源单独标明。饮水和钠每小时数值只显示用户声明的已演练摄入量；出汗率不直接转成摄入目标。无饮食日志、餐单、能量账本写入 |
| `athlete-race-strategy` | `list_goals`, `get_today_report`, `preview_race_strategy`, `preview_race_segments` | 跑步可预览一般目标配速；跑骑泳及铁三分项可输出用户目标的单位换算、累计时间、分项执行检查和可选的已演练补给可取用核对。无成绩预测、未经验证的功率策略或赛事官方规程验证 |
| `periodic-training-summary` | `get_periodic_training_summary`, `render_periodic_training_poster` | 从当前用户私有库按日历周期汇总；可输出 PNG 海报，缺失计划关联时不计算完成率；不走 OpenClaw 投递 |
| `training-memory` | `preview_training_memory`, `confirm_training_memory`, `list_training_memory`, `get_training_preferences`, `preview_training_preferences`, `confirm_training_preferences` | 自由文本偏好笔记不自动转为排课参数；结构化偏好经预览/确认后写入私有画像。部分身体状态不等于完整 Check-in，也不自动解除安全限制 |
| `running-form-analysis` | `get_running_form_runtime`, `start_running_form_analysis`, `get_running_form_job`, `get_running_form_contact_sheet` | 本地 CLI 暂存视频后，MCP 仅接收当前用户的任务 ID；后台执行姿态、评分和报告逻辑，完成后删除暂存原视频。缺少可选依赖或姿态模型时返回 `setup_required`；未评估维度保持未评估，不做医学诊断。可在结果完成后读取带证据标注的关键帧拼图；当前不支持在聊天渠道直接上传视频。 |

跑姿视频的本机入口是 `athlete-growth running-form-stage <视频路径>`；模型与依赖状态由 `athlete-growth running-form-runtime` 检查。模型存于私有数据目录，不进入产品仓库。用户本机需运行 `athlete-growth running-form-setup` 在私有目录创建 Python 3.12 专用环境，并运行 `athlete-growth running-form-install-model` 下载 Google 官方 Pose Landmarker Full 模型；也可用 `--from-file` 安装兼容的 `.task` 模型。模型未就绪时不能声称跑姿已分析。

所有 Skill 的写入指令都受当前产品 Agent 的用户确认与工具边界约束：先展示具体记录或草案，仅在用户明确同意且存在对应产品工具时写入。Skill 中的数值阈值和状态标签不能覆盖当前确定性安全结果；没有可比数据时不推断成绩、伤病风险或“可以加量”。


## 有氧持续跑分析扩展

`analyze_session` 的 `aerobic_run_analysis` 是三项同等核心评价：强度控制、过程稳定性、后程耐力维持。可选 `aerobic_context` 仅接收本次明确输入或已确认来源的目标与主观反馈，不保存状态或推断 LT1。完整规则见 `docs/aerobic-continuous-run-analysis.md`。

私有 FIT 逐点记录在分析层内处理；对话只得到范围、覆盖、汇总和有可靠对应的圈段环境，不返回坐标、原始系列或私有路径。解耦为有条件的描述性比值，与实验室经济性和统一合格线不同。
