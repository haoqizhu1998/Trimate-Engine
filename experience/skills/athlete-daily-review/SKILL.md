---
name: athlete-daily-review
description: 用最新同步状态、日报周报和活动证据回答今天怎么练、训练变化与提醒；当用户要日常训练分析时启用。
metadata:
  version: "0.5.0"
---

# 日常训练复盘

读取 `get_sync_status`，再按问题读取 `get_today_report`、`get_weekly_report`、`list_activities` 或 `list_notifications`。对新提醒说明触发依据；对已过期或缺失数据说明可能影响，不把旧报告当作今日状态。“今日分析”用 `get_today_report` 的 `period` 作为标题日期；要提昨日训练时使用 `list_activities(day="yesterday")` 返回的档案时区日历日，不依赖最新活动排序。

先讲最重要的训练状态与安全提示，再讲依据、数据缺口和下一步。主观 Check-in 不存在时把恢复准备度记为未知。发现疼痛或疾病信号时转入恢复 Skill；用户想把建议变成目标或计划时转入目标计划 Skill。

不要凭一次观测推断长期趋势，也不要把相关性说成因果。用户只问一个指标时保持回答聚焦。

HRV 问题读取日报 `hrv_context`，核对最近一晚日期、七天有效夜数和前 21 天参考夜数。只在两个窗口都充分时解释数值差异；这不是佳明个人基线，也不单独批准强度课。方法边界见 `../../docs/hrv-recovery-methodology.md`。

## 今日分析的默认展示

按 `../../docs/training-analysis-output-v3.md` 的完整六栏输出：**训练总结 → 身体状态 → 当前训练目标 → 详细数据分析 → 原因分析 → 未来建议**。有数据的栏目默认展开，不能把睡眠、HRV、心率、主观状态和近期训练压缩为“状态一般”。先读 `list_goals` 和 `list_training_plans`，只陈述已保存的有效目标和已确认计划；没有则标未知。每个主要判断写明观测值、个人参照、解读边界与下一步；缺少参照时只解释观测。睡眠写当晚 `objective.sleep_hours`，28 天平均只作有日期范围的历史参照；HRV 写最近一晚日期与数值，只有样本足够时再写七天对前 21 天的数值变化。主观状态缺失时写“尚无主观反馈”，不写“状态正常”。

完整今日分析默认组合 `athlete-decision-coach` 取得 `preview_training_decision`，明确写系统推荐、允许选项及依据；按 `planned_sessions` 与 `planned_session_actions` 说明已确认的今日课表以及每个允许选项对应的执行或改课预览路径。决策引擎的安全层级仍是常规／轻松／暂停，候选改课参数不是已生效的计划，也不能自动确认或保存。用户只问一个指标时直接回答该指标。若同时询问昨日训练和今日状态，先让 `workout-feedback` 完整复盘昨日活动，再在本 Skill 中只写今日恢复、训练背景与决策，不重复昨日逐圈。
