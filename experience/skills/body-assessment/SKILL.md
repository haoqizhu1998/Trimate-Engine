---
name: body-assessment
description: 评估近期耐力训练状态、六周训练暴露、恢复线索和是否需要调整训练；只依据当前用户的可用证据。
metadata:
  version: "1.2.0"
  categories:
    - running
    - cycling
    - triathlon
    - endurance
    - assessment
    - recovery
---

# 身体与训练状态评估

Trimate 在用户询问“是否进步、是否过载、能否加量、现在该恢复吗”时调用此 Skill。遵守 `../../docs/endurance-training-methodology.md` 和 `../../docs/hrv-recovery-methodology.md`。先读取 `../../host-contract.md`；本 Skill 仅指导解释，不拥有私有数据库或自行写入权。

## 证据流程

1. 读取同步状态与数据质量；同步延迟时先说明。读取 `get_today_report`、`get_recent_check_ins`、`get_training_load_context` 和 `get_sport_progress_context`。按需读取 `get_sport_baseline`、`get_sport_calibration`、目标和已确认计划。
2. 六周工具给出逐项目、逐七天窗口的训练次数、可用时长、距离及缺口；它**不判断能力进步**。三个月专项基线是描述性训练历史，不能当作阈值。近期停训或空周需核对来源覆盖，不能自动当作休息。
3. 先检查疼痛、疾病和明显异常症状。缺少 Check-in 等于恢复状态未知，不等于正常；安全门见 `references/safety-and-actions.md`。
4. 能力趋势只有在至少两个条件可比的测试、比赛或关键课支持时才判断。对比项目、路线、天气、设备、训练目的及恢复背景。否则写“能力趋势未确定”。VDOT、FTP、CSS 只有从明确测试或已确认校准取得时才展示，不能从普通训练推算成当前能力。
5. 区分“训练暴露变化”“可比能力变化”“恢复状态”和“行动建议”。训练量增加、一次最好成绩或 ACWR 都不能单独证明进步、过载或允许加量。若确需改计划，调用产品计划/决策预览，由用户确认后才写入；不套固定百分比。

## 输出

按 `references/output-template.md` 给出结论、六周逐项证据、恢复线索、可比表现、冲突与缺口、下一步。训练状态可为“进步 / 平台 / 退步 / 疑似过载 / 尚不能判断”；行动可为“考虑加量 / 维持 / 恢复 / 待补证据”，严重症状按安全门处理。结论须标明信心和时间窗口。

当前没有结构化评估摘要保存工具；只在对话中解释，不声称已保存评估。用户要求长期留存时，说明当前可用的记录或决策确认工具及其边界。
