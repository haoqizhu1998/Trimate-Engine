# 训练补给预览的方法与边界

`preview_planned_fueling` 先按计划 ID 和课次 ID 查找**最新已批准**计划。若该课次属于骑跑或其他组合课，使用同一天、同一 `brick_id` 的全部分项，按课表顺序汇总计划时长。它保留每段项目和时长，不把两次无关训练合并成一次连续补给窗口。课表强度由字段映射为易、中、强，仅是计划标签，不是实际运动强度。

体重优先使用用户本次给出的数值，否则使用当前用户近 90 天内的有效身体体重记录，并显示记录时间和证据 ID；缺少体重时仍返回课表背景和通用碳水练习范围，但不猜体重或蛋白量，并标明缺口。课表时长与实际训练时长可能不同，训练后应以实际记录复核。

碳水范围是按时长和课表强度的一般练习参考；长时间轻松课采用较低的练习范围。IOC 运动营养资料给出随持续时间增加的 30、60、最高约 90 g/h 的参考梯度，同时强调高摄入需训练胃肠耐受。[IOC 运动中碳水摄入资料](https://stillmed.olympics.com/media/Document%20Library/OlympicOrg/IOC/Who-We-Are/Commissions/Medical-and-Scientific-Commission/Encyclopaedia/2014_Maughan_002.pdf)。工具不把参考上限当作用户已验证的比赛目标；实际携带份数、可取用时点、成分标签和胃肠反应须另行核对。

饮水与钠的个人 `ml/h`、`mg/h` 字段只在用户明确提供**已演练摄入量**时显示；否则为 `null`。出汗率是流失观测，不等于应等量饮入。IOC 热环境共识强调环境、运动强度和个体差异，以及避免过量饮水；[IOC 热环境共识](https://stillmed.olympics.com/media/Documents/Athletes/Medical-Scientific/Consensus-Statements/Recommendations-regulations-for-sport-events-in-the-heat-2023.pdf)。ACSM 的[耐力运动低钠血症讨论](https://acsm.org/industry-presented-webinar-qa-exercise-associated-hyponatremia-in-endurance-sports/)也提示不要用额外钠抵消过量饮水。此预览不替代个体营养评估，尤其不用于疾病、药物或进食障碍相关处方。
