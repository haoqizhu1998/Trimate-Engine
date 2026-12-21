/* The catalog is the product contract. Writes can only use a one-time server ticket. */
(() => {
'use strict';
const sections = {
 '今天与恢复':{
   preview_check_in:'体感签到',preview_training_decision:'今日训练决策',get_today_report:'完整日报',get_recent_check_ins:'签到历史',
   assess_return_to_training:'复训评估',list_training_decisions:'决策记录',record_decision_outcome:'记录训练反应'
 },
 '目标与计划':{
   list_goals:'我的目标',propose_goal:'制定目标',preview_goal_change:'修改或删除目标',list_training_plans:'训练计划',
   preview_plan:'七天排课',preview_plan_blocks:'多周重点安排',review_plan:'复核计划',preview_plan_adjustment:'调整单节课',
   preview_plan_update:'更新整周计划',list_open_planning_drafts:'待确认草案',list_plan_execution:'课表执行情况',
   compare_plan_actual:'计划与实际对照',preview_plan_execution:'核对课次完成情况'
 },
 '训练与能力':{
   list_activities:'活动记录',get_activity_detail:'活动详情',analyze_session:'单次训练专项分析',get_activity_segment_page:'设备分段明细',
   get_training_load_context:'训练负荷',get_sport_progress_context:'六周训练量对比',get_sport_baseline:'专项基线',
   get_sport_calibration:'当前运动阈值',preview_sport_calibration:'校准运动阈值',analyze_response_samples:'成对数据分析'
 },
 '复盘与海报':{
   get_weekly_report:'完整周报',get_periodic_training_summary:'阶段训练总结',render_periodic_training_poster:'生成训练海报'
 },
 '赛事与补给':{
   preview_race_strategy:'比赛执行策略',preview_race_segments:'分项与换项时间表',preview_fueling_plan:'训练与赛事补给',
   preview_planned_fueling:'课表补给预览',preview_fueling_logistics:'补给携带与取用'
 },
 '成长与偏好':{
   get_profile_summary:'我的档案',get_growth_profile:'成长画像与适应建议',list_growth_history:'成长历史',
   revoke_growth_adaptation:'停用适应建议',get_training_preferences:'查看训练偏好',preview_training_preferences:'更新训练偏好',
   list_training_memory:'查看训练笔记',preview_training_memory:'新增训练笔记'
 },
 '跑姿分析':{
   get_running_form_runtime:'检查跑姿分析环境',start_running_form_analysis:'启动已暂存的视频分析',get_running_form_job:'查看跑姿报告',
   get_running_form_contact_sheet:'跑姿关键帧'
 },
 '设备与通知':{
   get_sync_status:'同步状态',run_sync_now:'立即同步已连接设备',get_device_connection_status:'设备连接',query_device_source:'查询其他设备并入库',
   get_data_quality:'数据质量',list_notifications:'通知中心',mark_notification_read:'标记通知已读'
 },
 '系统与方法':{
   get_method_context:'查训练方法',get_onboarding_status:'初始化与接入状态',get_capability_catalog:'产品能力目录',get_runtime_status:'系统版本与运行状态'
 }
};
const confirmations={
  confirm_check_in:'保存签到',confirm_plan_execution:'保存执行结果',confirm_sport_calibration:'保存阈值',
  confirm_goal:'保存目标',confirm_goal_change:'确认目标变更',confirm_plan:'批准课表',
  confirm_training_preferences:'保存训练偏好',confirm_training_memory:'保存笔记',
  confirm_growth_adaptation:'启用适应建议',confirm_training_decision:'记录本次决策'
};
const titles=Object.assign({},...Object.values(sections),confirmations);
// Direct actions only. A confirmation requires a valid preview in the workbench.
window.trimateActions=()=>Object.entries(sections).flatMap(([group,items])=>
  Object.entries(items).filter(([id])=>!confirmations[id]).map(([id,label])=>({id,label,group})));
const help={
  preview_check_in:'按实际体感填写，未保存前不会影响今天的记录。',preview_training_decision:'先看本机给出的选项和依据，再决定是否记录。记录选择不会自动改课。',
  propose_goal:'新建时填写你的想法、目标类型、标题和优先级。先保存草案，核对后再正式确认。',preview_goal_change:'更改目标会保留版本。请核对所选目标及关联计划。',
  preview_plan:'选择已确认的目标，填写开始日期、每周总时长和各天可用时间。草案与正式课表分开保存。',preview_plan_blocks:'多周安排是阶段预测。只有首周课表可以确认，后续每周复核。',
  preview_plan_execution:'活动匹配仅供参考。请逐项核对实际完成情况，主观反馈由你填写。',preview_sport_calibration:'使用已完成的测试结果，注明测试方法和日期。',
  run_sync_now:'确认后会尝试执行本机所有已启用的设备同步策略。带 GPS 的佳明跑步入库后会自动加入地图。',
  preview_training_memory:'“手动训练”会新增一次运动。如果设备已经记录了本次训练，选“身体状态”写下练后感受即可。',
  query_device_source:'仅连接已授权的本机桥接。查询会将这段时间的记录去重后保存，最长 31 天。',
  get_sync_status:'检查已连接来源、后台同步策略和最近一次运行结果。',render_periodic_training_poster:'生成 PNG 海报需要 macOS 和 Swift。其他系统可查看「阶段训练总结」。分享前请核对个人信息。',
  assess_return_to_training:'供训练复盘参考，不能用作诊断或医疗许可。',preview_fueling_plan:'请只填写自己已经验证的补给条件。',get_weekly_report:'留空按档案中的今天计算。计划执行结果以已核对的课次为准。'
};
const labels={
  name:'名称',source:'来源',units:'单位',timezone:'时区',result:'结果',id:'编号',description:'说明',reason:'原因',
  day:'日期',check_in:'签到',check_ins:'签到历史',data:'数据',decisions:'训练决策',options:'允许的选项',recommendation:'建议',
  active:'生效中',blocked:'暂不可用',goal:'目标',goals:'目标清单',sessions:'课次',plans:'计划',plan:'课表',drafts:'草案',
  activities:'活动',activity:'活动详情',feedback:'反馈',confirmed:'已确认',recorded:'已记录',summary:'摘要',
  selected_option:'选择',next_steps:'下一步',version:'版本',today:'今天',subjective:'主观状态',objective:'客观指标',
  safety:'安全提示',analytics:'分析',actions:'建议',level:'等级',risk_level:'风险提示',metrics:'指标',details:'明细',
  notifications:'通知',policies:'同步策略',last_run:'上次同步',next_run_at:'下次同步',enabled:'已启用',count:'数量',
  last_success_at:'上次成功',completed_at:'完成时间',started_at:'起始时间',created_at:'创建时间',missing_fields:'待补充信息',
  steps:'步数',sleep_hours:'睡眠（小时）',resting_hr:'静息心率',avg_hr:'平均心率',max_hr:'最高心率',
  hrv_context:'夜间 HRV',training_load:'训练负荷',distance_m:'距离（米）',duration_min:'时长（分钟）',
  evidence:'依据',limitations:'局限',warnings:'提示',message:'说明',candidate_adaptation:'待核对的适应建议',active_adaptation:'已启用的建议'
};
Object.assign(labels,{
  goal_type:'目标类型',proposed_goal:'目标草案',target_goal:'原目标',replacement_goal:'替代目标',requires_confirmation:'需要确认',
  affected_plan_ids:'受影响的课表',plan_review_required:'需要重审课表',saved:'已保存',already_confirmed:'已确认过',proposed:'即将保存',
  assumptions:'采用的假设',conflicts:'目标冲突',risk:'安全判断',risk_reasons:'判断依据',safety_actions:'安全提示',reasons:'依据',
  data_gaps:'数据缺口',confidence:'置信度',disclaimer:'使用边界',interpretation:'解读提示',calendar_date:'日期',start:'开始',end:'结束',
  plan_scope:'排课范围',planned_sessions:'已批准课次',planned_session:'计划课次',planned_sessions_truncated:'仅展示部分课次',
  planned_session_actions:'各选项对应的执行方式',plan_change_applied:'已修改计划',planned_duration_min:'计划时长（分钟）',
  planned_sport:'计划项目',planned_distance_m:'计划距离（米）',planned_session_type:'计划课型',confirmed_execution_status:'已核对状态',
  candidate_preview:'可选调整',adjustment_intent:'调整意图',requires_separate_plan_preview:'需要单独预览改课',
  recommended_option:'本机建议',recommendation_basis:'建议依据',requests:'请求',decision:'训练决策',responses:'签到内容',
  evidence_status:'证据来源',evidence_ids:'依据记录',execution:'执行结果',executions:'已核对课次',comparison:'计划与实际对照',
  pending_reviews:'待核对课次',unplanned_activities:'未匹配活动',match_state:'候选状态',activity_candidates:'可选活动',
  activity_date:'活动日期',same_sport:'项目相同',window_days:'统计天数',window:'统计周期',period:'统计日期',
  total_count:'记录总数',total_minutes:'总分钟数',total_sessions:'训练次数',total_duration_minutes:'总时长（分钟）',
  avg_duration_minutes:'平均时长（分钟）',discipline_breakdown:'分项汇总',partial:'周期尚未结束',training_data:'训练汇总',body_data:'身体数据',
  daily_details:'每日记录',known_minutes:'已知时长（分钟）',duration_missing_sessions:'缺少时长的课次',per_sport_minutes:'各项目分钟数',
  key_sessions:'关键课次数',distance:'距离',per_sport_distance_m:'各项目距离（米）',known_per_sport_distance_m:'已知分项距离（米）',
  sessions_with_distance:'设定了距离的课次',distance_missing_sessions:'未指定距离的课次',brick_count:'组合课次数',two_session_days:'双练日',
  planning_context:'排课依据',intensity_guidance:'强度说明',change_reason:'变更原因',expected_load:'计划负荷',outcome_note:'执行备注',
  block_cycle:'阶段安排',block_week_index:'阶段周序号',goal_conflicts:'目标冲突',requested_sports:'请求的项目',unscheduled_sports:'未排入的项目',
  current_preferences:'当前偏好',proposed_preferences:'预览偏好',training_preferences:'训练偏好',application_limits:'适用范围',changed:'发生变化',
  latest_plan:'最近的课表',confirmed_goals:'已确认的目标',saved_plan_count:'已保存课表数',outcome_count:'已有反馈',
  completed_count:'确认完成次数',objective_activity_days:'有活动记录的天数',plan_changed:'计划已变更',active_adaptation:'当前适应建议',
  acute_load:'近期负荷',chronic_weekly_load:'历史周均负荷',acute_chronic_ratio:'负荷比',duration_min_7d:'近 7 天时长（分钟）',
  sessions_7d:'近 7 天次数',sessions_28d:'近 28 天次数',minutes_7d:'近 7 天分钟数',distance_m_7d:'近 7 天距离（米）',
  load_method:'负荷口径',load_7d:'近 7 天负荷',load_ratio:'负荷比',load_28d_weekly_average:'近 28 天周均负荷',comparable_load_sessions:'可比课次',
  activity_count:'活动次数',check_in_days:'签到天数',context:'其他信息',load_comparable_count:'可比样本数',consistency_days_28d:'近 28 天训练日',
  latest_night_date:'最近记录日期',latest_night_ms:'最近 HRV（毫秒）',is_current_night:'最近一晚',recent_7d_mean_ms:'近 7 天均值（毫秒）',
  prior_21d_mean_ms:'此前 21 天均值（毫秒）',recent_7d_nights:'近 7 天有效晚数',prior_21d_nights:'此前 21 天有效晚数',
  actual:'实际完成',items:'记录',records:'记录',truncated:'还有其他记录',record_count:'记录数',finding_count:'问题数',findings:'问题详情',
  athlete_id:'档案编号',display_name:'我的名字',checked_at:'检查时间',interval_minutes:'同步周期（分钟）',lookback_days:'回看天数',
  activity_detail_coverage:'活动详情覆盖',activity_detail_coverage_by_source:'按来源统计',backlog:'待处理',last_analysis:'上次分析',
  complete:'完整',summary_only:'仅摘要',unread_notifications:'未读通知',on_demand:'主动查询',background_policies:'后台同步策略',
  last_query:'上次查询',setup_status:'配置状态',authorization_status:'授权情况',available:'当前可用',setup_command:'本机安装命令',
  missing_python_modules:'缺少的依赖',model_installed:'姿态模型已安装',strategy:'比赛策略',event:'赛事',pacing:'节奏管理',
  target_pace_min_per_km:'目标配速（分钟/公里）',equipment:'装备',logistics:'赛前准备',pre_session:'训练前',during_session:'训练中',
  post_session:'训练后',carbohydrate_g_per_hour:'每小时碳水（克）',fluid_ml_per_hour:'每小时饮水（毫升）',sodium_mg_per_hour:'每小时钠（毫克）',
  preview_hash:'预览校验值',next_step:'下一步',source_idea:'原始想法',proposed_feedback:'本次反馈',is_current:'当前版本',
  record_id:'记录编号',activity_id:'活动编号',preferences:'偏好',constraints:'排课限制',allowed_sports:'可用项目',requested_constraints:'本次排课要求',
  observed_week_minutes:'各周已观察时长',recent_7d_minutes:'近 7 天训练分钟',recent_7d_activity_count:'近 7 天活动次数',
  weeks:'各周训练量',first_21d_duration_min:'前 21 天时长（分钟）',last_21d_duration_min:'后 21 天时长（分钟）',
  fitness_trend:'体能趋势',quality_checked_sessions:'通过质量检查的活动',duration_change_percent:'时长变化（%）',
  duration_coverage:'有时长的活动数',distance_coverage:'有距离的活动数',evidence_truncated:'依据记录已截断',
  pace_min_per_km:'每公里配速（分钟）',pace_min_per_100m:'每百米配速（分钟）',speed_km_per_hour:'速度（km/h）',
  avg_power_w:'平均功率（W）',avg_cadence_rpm:'平均踏频或步频',elevation_gain_m:'累计爬升（米）',elevation_loss_m:'累计下降（米）',
  avg_temperature_c:'平均设备温度（℃）',index:'分段序号',comparison_to_previous:'与上一段比较',delta:'差值',direction:'方向',
  metric:'指标',meaning:'读数解释',heart_rate_delta_bpm:'心率变化（bpm）',total_segments:'全部分段数',returned_segments:'本页分段数',
  source_reported_lap_count:'设备报告分段数',has_more:'还有后续分段',next_offset:'下一页起点',total_recorded_laps:'已存分段数',
  training_summary:'训练总结',body_state:'身体状态',current_training_goal:'当前训练目标',detailed_data_analysis:'详细数据',
  cause_analysis:'可能原因与限制',future_recommendations:'下次建议',structured_report:'完整训练报告',section_order:'报告顺序',
  sections:'分析内容',sport_module:'专项数据',observed_metrics:'设备记录',calculated_metrics:'计算值',not_yet_analyzed_by_product:'尚未分析',
  observed_internal:'身体反应',subjective_response:'主观感受',recent_wellness:'近期状态',type_specific_execution:'课型执行情况',
  aerobic_run_analysis:'有氧跑分析',environment_context:'环境信息',quality_flags:'质量提示',source_count:'来源数',
  analysis_sections:'分析明细',lap_splits:'分段记录',lap_pacing_pattern:'分段节奏',similar_sessions:'相似训练',segment_paging:'分段分页',
  detail_sync:'明细同步',aligned_environment:'对应环境',source_sport:'设备运动类型',source_activity_id:'关联活动编号',
  high_intensity_pct:'高强度占比（%）',hr_drift_pct:'心率漂移（%）',resting_hr_baseline_28d:'28 天静息心率基线',
  sleep_hours_baseline_28d:'28 天睡眠时长基线',hrv_baseline_28d:'28 天 HRV 基线',hrv_overnight_mean_28d:'28 天夜间 HRV 均值',
  body_battery_baseline_28d:'28 天身体电量基线',weight_kg_latest:'最近体重（kg）'
});
const words={...window.trainingValues,completed:'已完成',pending:'待处理',low:'低',high:'高',unknown:'未知',failed:'失败',approved:'已批准',
  draft:'草案',missing:'暂无记录',active:'生效中',none:'未设置',metric:'公制',ready:'就绪',unavailable:'暂不可用',
  'garmin-cn':'佳明中国区','garmin-global':'佳明国际区',coros:'高驰',suggested:'有同日候选',suggested_moved:'有相邻日候选',
  ambiguous:'候选有歧义',no_activity:'没有候选活动',activity_and_user_report:'活动记录与自述',user_report_only:'本人自述',
  'safety override':'以安全规则为先',not_verified:'尚未核验',setup_required:'需配置',same_day:'同一天',
  'title uses the user\'s original idea':'标题沿用目标想法', 'priority defaults to 3 of 5 until the user changes it':'未填写优先级，暂用 3 / 5',
  'daily check-in':'当天签到','training activities':'训练记录','comparable training-load scores unavailable':'可比的训练负荷',
  'heart-rate drift':'心率漂移','prior three-week load baseline':'此前 3 周负荷基线','resting heart rate baseline':'静息心率基线',
  'HRV baseline':'HRV 基线','sleep baseline':'睡眠基线','body battery baseline':'身体电量基线','body weight':'体重',
  'objective daily summary':'设备当日摘要','sleep duration':'睡眠时长','no activities in period':'本周期内没有活动',
  'plan completion not calculated without session mapping':'未关联计划课次，暂不计算完成率',
  'Complete a check-in before relying on readiness guidance.':'请先完成今日签到，当前准备度未知。',
  'Do not perform intense training today.':'今天暂停高强度训练。','Reduce intensity and reassess during the session.':'降低强度，观察训练中的感受。',
  'Seek appropriate healthcare professional guidance if symptoms are concerning or persistent.':'如有明显不适或症状持续，请寻求专业医护人员的帮助。',
  'Proceed within the approved plan and normal constraints.':'遵守已批准的计划和日常限制。',
  'Prefer easy activity and monitor how you feel.':'优先选择轻松活动，留意身体感受。',
  'General wellness guidance only; not medical diagnosis or treatment.':'仅提供一般健康指导，不用于疾病诊断或治疗。',
  'Use an easier or shorter session within current constraints.':'按当前限制降低强度或缩短时间。',
  'Pause training and reassess; seek appropriate help for concerning symptoms.':'暂停训练，重新评估。如有明显不适请寻求专业帮助。',
  'Only observed records are summarized; missing fields are omitted.':'仅汇总已记录的内容，缺失字段不显示。',
  'Same-day or adjacent-day activity links are suggestions only. The athlete must confirm the linked session, completion status, effort and symptoms.':'同日或相邻日活动仅供参考，关联、完成状态和主观情况都需要本人核对。',
  'missing check-ins are unknown, never evidence of good recovery':'未签到时恢复状态未知。',
  'not_checked; cached query results only':'仅查看既往查询记录，未在线核对授权',
  'On-demand ingestion does not enable background sync or generate notifications.':'主动查询并入库不会开通后台同步或发送通知。',
  'seven-day evidence-bounded plan; no fixed multiweek progression':'仅当前七天可执行，后续每周需要复核。',
  'Expected load is planned minutes only, not TSS or physiological load.':'计划负荷仅表示计划训练分钟数，不等同于 TSS 或生理负荷。',
  'provisional restart or unknown baseline; short easy sessions only':'复训或基线未知，暂时只安排短时轻松课。',
  'Stay within the usual routine or confirmed plan; do not add load.':'保持平时的安排或已批准的计划，不额外增加负荷。',
  'current low-risk report':'本次报告风险较低',already_confirmed_execution:'这节课的执行情况已经核对',
  follow_confirmed_session:'按已批准课表执行',pause_and_review_plan:'暂停并复核计划',preview_full_plan_update:'复核整周计划',
  preview_shorten:'缩短本节课',recorded_device_laps:'设备分段',first_segment:'首段',not_comparable:'不可比较',
  descriptive_adjacent_change:'与上一段的变化',higher:'增加',lower:'降低',unchanged:'不变',
  'recorded device laps are unavailable':'未取得设备分段','source lap count differs from stored lap rows':'设备报告与已存分段数不一致',
  'activity has quality flags; adjacent comparisons are withheld':'数据质量存疑，暂不比较相邻分段',
  'adjacent lap distances differ or are missing':'相邻分段距离差异较大或缺失','lap or interval details unavailable':'缺少分段或间歇细节',
  'pace higher means slower; speed or power higher means faster/higher output':'配速数值越高表示越慢，速度或功率数值越高表示速度越快或输出越高。',
  'lap duration or distance is unavailable':'分段时长或距离缺失','mixed or unknown sport':'混合或未知项目',
  'some sessions lack usable duration or have quality flags':'部分活动缺时长或有质量提示',
  'empty weeks may mean rest or incomplete sync; verify source coverage':'空白周可能休息或同步不完整，请核对数据来源',
  'current day may be incomplete':'今天的记录可能还不完整','multisport distance is not comparable to single-sport distance':'多项运动的距离无法与单项直接比较',
  observed:'已有记录',not_determined:'尚不能判断',unclassified:'课型待确认',interval:'间歇训练',continuous:'连续训练',
  continuous_or_variable:'连续或变速训练',long_relative_to_history:'相对个人历史的长时训练',late_output_lower:'后段输出较低',
  late_output_higher:'后段输出较高',output_similar:'前后输出接近',lower_late:'后段工作组输出较低',higher_late:'后段工作组输出较高',
  similar:'输出接近',insufficient_execution_detail:'执行细节不足，无法比较',not_confirmed:'待本人核对',
  not_assessed:'尚未评估',read_today_report_and_check_ins_separately:'请另看今日报告与近期签到',
  'compare late output, HR and reported effort in the next same-type run':'下次同类跑步时，对照后程输出、心率和主观用力感。',
  'RPE, pain and next-day response; never auto-add volume':'观察用力感、疼痛和次日反应，不自动增加训练量。'
};
const n=(tag,cls,text)=>{
  const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e;
};
const btn=(caption,fn,cls='outline')=>{const b=n('button',cls,caption);b.type='button';b.onclick=fn;return b};
const keyName=k=>Object.hasOwn(labels,k)?labels[k]:Object.hasOwn(window.trainingLabels,k)?window.trainingLabels[k]:
  Object.hasOwn(words,k)?words[k]:k.replaceAll('_',' ');
const verbatim=new Set(['name','title','description_user','idea','source_idea','note','reason','target_metric','query','event_name','location','display_name','objective','stimulus_name','outcome_name']);
const val=(v,k='')=>{
  if(v===null||v===undefined)return '暂无';
  if(typeof v==='boolean')return v?'是':'否';
  if(k==='missing_fields')return keyName(String(v));
  if(k==='metric'&&typeof v==='string'&&Object.hasOwn(labels,v))return labels[v];
  if(['preferred_quality_weekday','preferred_long_weekday'].includes(k)&&Number.isInteger(v))return '周'+'一二三四五六日'[v];
  if((k==='status'||k==='effect')&&v==='partial')return '部分完成';
  if(k==='status'&&v==='running')return '运行中';
  return !verbatim.has(k)&&Object.hasOwn(words,v)?words[v]:String(v);
};
const isMeta=k=>/(?:^|_)(?:ids?|hash|version)$/.test(k)&&k!=='version'&&k!=='id';
function report(obj,depth=0,full=false,parent=''){
  const root=n('div','wb-block');
  if(!obj||typeof obj!=='object'){root.textContent=val(obj,parent);return root}
  const entries=Object.entries(obj);
  if(!entries.length)root.append(n('p','muted','暂无记录'));
  if(depth>9){root.append(n('pre','',JSON.stringify(obj,null,2)));return root}
  const metadata={};
  for(const [k,v] of entries){
    if(!full&&isMeta(k)){metadata[k]=v;continue}
    const key=Array.isArray(obj)?parent:k;
    const label=Array.isArray(obj)?'第 '+(Number(k)+1)+' 项':keyName(k);
    if(v!==null&&typeof v==='object'){
      const sub=n('details','wb-sub'),count=Array.isArray(v)?' · '+v.length:'';
      sub.append(n('summary','',label+count));
      const fill=()=>{if(sub.children.length===1)sub.append(report(v,depth+1,full,key))};
      if(full||(depth<1&&entries.length<12&&Object.keys(v).length<18)){fill();sub.open=true}
      sub.ontoggle=()=>{if(sub.open)fill()};
      root.append(sub);
    }else{
      const row=n('div','wb-line');
      row.append(n('span','muted',label),n('span','',val(v,key)));root.append(row);
    }
  }
  if(Object.keys(metadata).length){
    const meta=n('details','wb-sub');
    meta.append(n('summary','','记录编号与版本'),report(metadata,depth+1,true));root.append(meta);
  }
  return root;
}
const clean=obj=>Object.fromEntries(Object.entries(obj).filter(([,v])=>v!=null));
const join=items=>items.filter(v=>v!==null&&v!==''&&v!==undefined).join(' · ');
const minutes=v=>Number.isFinite(v)?Number(v.toFixed(1))+' 分钟':null;
const km=v=>Number.isFinite(v)?Number((v/1000).toFixed(2))+' km':null;
const activity=a=>join([a.session_date||a.activity_date||a.date||a.occurred_at?.slice(0,10),
  val(a.sport||a.planned_sport),a.session_type?val(a.session_type):null,
  minutes(a.duration_min??a.planned_duration_min),km(a.distance_m??a.planned_distance_m)]);
const goalTitle=g=>g?.title||'未命名目标';
const planTitle=p=>join([p.start_date||p.sessions?.[0]?.session_date,'第 '+p.version+' 版',(p.sessions?.length||0)+' 节']);
const draftTitle=d=>d.proposed_goal?goalTitle(d.proposed_goal):d.plan?planTitle(d.plan):val(d.action)+' · '+goalTitle(d.target_goal);
const revision=d=>clean({proposal_id:d.proposal_id,expected_revision:d.revision,idea:d.idea,...d.proposed_goal});
const collectDetails=(o,title,source,open=false)=>{
  const d=n('details','wb-more');d.open=open;
  d.append(n('summary','',title));const load=()=>{if(!d.children[1])d.append(report(source))};
  if(open)load();d.ontoggle=()=>{if(d.open)load()};o.append(d);
};
function brief(node,title,hint){
  const block=n('div','wb-card');
  if(title)block.append(n('h3','',title));
  if(hint)block.append(n('p','muted',hint));
  node.append(block);return block;
}
function metrics(node,items){
  const grid=n('div','wb-metrics');
  for(const [label,value] of items){
    if(value==null)continue;
    const tile=n('div','wb-number');tile.append(n('small','',label),n('strong','',value));grid.append(tile);
  }
  if(grid.children.length)node.append(grid);
}
function rowActions(parent,...buttons){
  const row=n('div','wb-actions');row.append(...buttons);parent.append(row);return row;
}
function compactGoal(g){
  return join([g.goal_type?val(g.goal_type):'待补目标类型',g.priority?'优先级 '+g.priority:null,
    g.deadline?'截至 '+g.deadline:null,g.target_metric?g.target_metric+' '+(g.target_value??''):null]);
}
function course(node,p,go){
  const panel=brief(node,planTitle(p),p.status?val(p.status):'');
  if(go)rowActions(panel,go('list_plan_execution',{plan_id:p.plan_id},'核对执行'),
    go('review_plan',{plan_id:p.plan_id},'复核'),go('preview_plan_update',{plan_id:p.plan_id},'更新整周'));
  for(const s of p.sessions||[]){
    const line=n('div','wb-course'),props={plan_id:p.plan_id,session_id:s.session_id};
    line.append(n('span','',activity(s)));
    if(go)rowActions(line,go('preview_plan_execution',props,'核对课次'),go('preview_plan_adjustment',props,'改课'),go('preview_planned_fueling',props,'补给'));
    panel.append(line);
  }
}
function calendarStamp(stamp,zone){
  if(!stamp)return '';
  const when=new Date(stamp);
  if(!zone||!Number.isFinite(+when))return stamp.slice(0,16).replace('T',' ');
  return new Intl.DateTimeFormat('sv-SE',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}).format(when);
}
function clock(minutes){
  if(!Number.isFinite(minutes))return null;
  const seconds=Math.round(minutes*60);
  return Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0');
}
function outputValue(m){
  if(Number.isFinite(m.pace_min_per_km))return clock(m.pace_min_per_km)+' /km';
  if(Number.isFinite(m.pace_min_per_100m))return clock(m.pace_min_per_100m)+' /100m';
  if(Number.isFinite(m.speed_km_per_hour))return Number(m.speed_km_per_hour.toFixed(2))+' km/h';
  return null;
}
function segmentPage(out,r,args,go){
  const rows=r.segments;
  const span=rows.length?'第 '+rows[0].index+' – '+rows.at(-1).index+' 段':'本页没有分段';
  const b=brief(out,span+' · 已存 '+r.total_segments+' 段','按设备记录逐段展示。相邻变化只描述输出和心率，无法单独判断疲劳或训练效果。');
  for(const s of rows){
    const d=n('details','wb-lap'),head=n('summary','');
    head.append(n('span','','第 '+s.index+' 段'),n('strong','',join([km(s.distance_m),clock(s.duration_min)])||'未记录距离和时长'));
    const stats=join([outputValue(s),Number.isFinite(s.avg_hr)?s.avg_hr+' bpm':null,Number.isFinite(s.avg_power_w)?s.avg_power_w+' W':null]);
    if(stats)head.append(n('span','muted',stats));
    d.append(head);
    d.ontoggle=()=>{
      if(d.open&&!d.children[1]){
        const item={...s};
        if(Number.isFinite(item.duration_min))item.duration_min=Number(item.duration_min.toFixed(3));
        d.append(report(item));
      }
    };b.append(d);
  }
  const nav=rowActions(out);
  if(r.offset>0)nav.append(go('get_activity_segment_page',{...args,offset:Math.max(0,r.offset-r.limit)},'上一页分段'));
  if(r.next_offset!=null)nav.append(go('get_activity_segment_page',{...args,offset:r.next_offset},'下一页分段'));
  nav.append(go('analyze_session',{record_id:r.record_id},'查看专项分析'));
}
function sessionReport(out,r,go){
  const reportData=r.structured_report,parts=reportData.sections,m=r.metrics||{},t=parts.training_summary;
  const h=brief(out,'训练总结 · '+val(t.identified_type),val(t.execution_judgement));
  metrics(h,[['训练时长',minutes(t.actual_duration_min)],['训练距离',km(t.actual_distance_m)],['平均配速或速度',outputValue(r.summary)]]);
  const state=brief(out,'身体状态',join([Number.isFinite(m.avg_hr)?'平均心率 '+m.avg_hr+' bpm':null,'主观感受'+val(parts.body_state.subjective_response)]));
  rowActions(state,go('get_recent_check_ins'),go('get_today_report'));
  const goal=brief(out,'当前训练目标',join([parts.current_training_goal.recorded_session_type||'设备未注明课型','计划达成情况'+val(parts.current_training_goal.plan_completion)]));
  rowActions(goal,go('list_goals'),go('list_plan_execution'));
  const total=r.segment_paging.total_recorded_laps;
  const details=brief(out,'详细数据 · '+val(r.sport),'已保存设备分段 '+total+' 条');
  if(total)rowActions(details,go('get_activity_segment_page',{record_id:r.record_id},'逐段查看'));
  collectDetails(details,'专项指标',reportData.sport_module,true);
  collectDetails(details,'执行与数据依据',parts.detailed_data_analysis);
  const reason=brief(out,'可能原因与限制',val(parts.cause_analysis.observed_execution_pattern)+'。仅凭平均值或前后段对比无法确定原因。');
  collectDetails(reason,'环境与证据限制',parts.cause_analysis);
  const recs=parts.future_recommendations.evidence_bound_actions||[];
  const next=brief(out,'下次建议','请结合训练目标与自身状态判断，改课需要单独预览。');
  for(const a of recs)next.append(n('p','',join([val(a.action),val(a.observe)])));
  rowActions(next,go('list_training_plans'),go('preview_training_decision'));
}
function progress(out,sports){
  out.append(n('p','note','每列为连续 7 天，按起始日标注。比较的是已记录的时长，无法单独判断体能变化或能否加量。'));
  for(const s of sports){
    const change=s.duration_change_percent;
    const b=brief(out,val(s.sport)+' · 训练分钟',join([
      '前 21 天 '+minutes(s.first_21d_duration_min),'后 21 天 '+minutes(s.last_21d_duration_min),
      Number.isFinite(change)?'变化 '+(change>0?'+':'')+change+'%':'暂无可比变化'
    ]));
    const chart=n('div','wb-weeks'),max=Math.max(1,...s.weeks.map(w=>w.duration_min||0));
    b.append(chart);
    const detail=n('p','');
    for(const [i,w] of s.weeks.entries()){
      const info=join([w.start+' 至 '+w.end,w.sessions+' 次',w.duration_coverage?'有时长 '+w.duration_coverage+' 次':'暂无可用时长',
        w.distance_coverage?'有距离 '+w.distance_coverage+' 次，合计 '+km(w.distance_m):null]);
      const col=btn('',()=>{
        for(const c of chart.children)c.setAttribute('aria-pressed',String(c===col));
        detail.textContent=info;
      },'wb-week');
      col.setAttribute('aria-label',info);col.setAttribute('aria-pressed',String(i===s.weeks.length-1));
      const track=n('span','wb-track'),bar=n('i','');
      bar.style.height=(100*w.duration_min/max)+'%';track.append(bar);
      col.append(n('span','',w.duration_coverage?String(Math.round(w.duration_min)):'—'),track,n('span','',w.start.slice(5)));
      chart.append(col);
      if(i===s.weeks.length-1)detail.textContent=info;
    }
    b.append(detail);
    if(s.data_gaps.length)b.append(n('p','muted',s.data_gaps.map(v=>val(v)).join('。')));
  }
}
function decisionChoices(out,r,go){
  const plans=r.planned_session_actions;
  for(const o of r.options){
    const b=brief(out,val(o.id),val(o.description));
    for(const s of plans[o.id]||[]){
      const line=n('div','wb-course');
      line.append(n('span','',join([activity(s),val(s.action)])));
      const c=s.candidate_preview;
      if(c?.tool==='preview_plan_adjustment'){
        const {plan_id,session_id,action,new_duration_min}=c;
        const reason=action==='skip'?'今日决策预览后考虑暂停':'今日决策预览后考虑降低强度';
        rowActions(line,go(c.tool,clean({plan_id,session_id,action,new_duration_min,reason}),
          action==='skip'?'核对跳过本课':'核对缩短至 '+new_duration_min+' 分钟'));
      }else if(s.requires_separate_plan_preview)rowActions(line,go('preview_plan_update',{plan_id:s.plan_id},'核对整周调整'));
      b.append(line);
    }
  }
}
function showSummary(out,id,r,args,go,resume,zone){
  const goals=r.goals||r.confirmed_goals;
  if(r.safety?.actions||r.safety_actions||r.risk?.actions){
    const s=r.safety||r.risk||{};
    brief(out,'安全提示 · '+val(r.risk_level||s.level),(r.safety_actions||s.actions||[]).map(x=>val(x)).join(' '));
  }
  if(r.blocked)brief(out,'当前条件下无法生成可执行的安排','请核对本机安全提示和数据缺口。');
  if(r.analytics?.metrics){
    const m=r.analytics.metrics;
    metrics(out,[['统计日期',r.period],['近 7 天训练',m.sessions_7d+' 次'],['近 7 天时长',minutes(m.duration_min_7d)],
      ['近 7 天负荷',m.acute_load],['静息心率',r.objective?.resting_hr],['睡眠（小时）',r.objective?.sleep_hours],
      ['最近 HRV（毫秒）',r.hrv_context?.latest_night_ms]]);
  }
  if(r.proposed_goal){
    const g=r.proposed_goal,b=brief(out,goalTitle(g),compactGoal(g));
    if(r.missing_fields?.length)b.append(n('p','warning','仍需填写'+r.missing_fields.map(keyName).join('、')));
    rowActions(b,go('propose_goal',revision(r),'继续填写'),go('list_open_planning_drafts',{},'查看草案'));
  }
  if(r.target_goal){
    brief(out,val(r.action)+' · '+goalTitle(r.target_goal),r.reason);
    if(r.replacement_goal)brief(out,'替换为 '+goalTitle(r.replacement_goal),compactGoal(r.replacement_goal));
  }
  if(Array.isArray(r.drafts)){
    if(!r.drafts.length)brief(out,'没有待处理的草案','确认后的目标和课表会出现在对应的清单。');
    for(const d of r.drafts){
      const b=brief(out,draftTitle(d),join(['第 '+d.revision+' 版',d.missing_fields?.length?'待补 '+d.missing_fields.map(keyName).join('、'):'待核对']));
      const actions=rowActions(b,btn('查看并核对',()=>resume(d)));
      if(d.proposed_goal)actions.prepend(go('propose_goal',revision(d),'继续填写'));
    }
  }
  if(Array.isArray(goals)||r.goal?.goal_id){
    const items=Array.isArray(goals)?goals:[r.goal];
    if(!items.length)brief(out,'还没有已确认的目标','可以先记下一个想法，稍后再补齐目标类型和期限。');
    for(const g of items){
      const b=brief(out,goalTitle(g),compactGoal(g));const a={goal_id:g.goal_id};
      rowActions(b,go('preview_plan',a,'七天排课'),go('preview_plan_blocks',a,'多周安排'),go('preview_goal_change',a,'调整目标'));
    }
    rowActions(out,go('propose_goal',{},'＋ 制定目标'),go('list_open_planning_drafts',{},'待确认草案'));
  }
  if(Array.isArray(r.plans)){
    if(!r.plans.length)brief(out,'还没有已批准课表','请先检查训练目标，再选择适合的排课方式。');
    for(const item of r.plans)if(item.plan)course(out,item.plan,go);
    rowActions(out,go('preview_plan',{},'七天排课'),go('list_open_planning_drafts',{},'查看草案'));
  }
  if(r.plan?.sessions)course(out,r.plan,r.confirmed?go:null);
  if(r.planned_session)brief(out,activity(r.planned_session),val(r.proposed?.status));
  if(Array.isArray(r.pending_reviews)){
    metrics(out,[['待核对',r.pending_reviews.length],['已核对',r.executions.length],['未匹配活动',r.unplanned_activities.length]]);
    for(const s of r.pending_reviews){
      const b=brief(out,activity(s),val(s.match_state)+' · 设备记录仅作候选，由你核对实际执行情况');
      const a={plan_id:r.plan_id,session_id:s.session_id};
      rowActions(b,go('preview_plan_execution',a,'核对课次'));
      for(const c of s.activity_candidates){
        const line=n('div','wb-course');line.append(n('span','',activity(c)));
        const choice={...a,activity_id:c.activity_id};
        rowActions(line,go('compare_plan_actual',choice,'计划对照'),go('preview_plan_execution',choice,'选该活动'));b.append(line);
      }
    }
    for(const a of r.unplanned_activities)brief(out,activity(a),'本次未匹配到计划内课次');
  }
  if(r.training_data){
    const t=r.training_data;
    metrics(out,[['覆盖日期',join([r.start_date,r.end_date])],['训练',t.total_sessions+' 次'],['累计',minutes(t.total_duration_minutes)],['平均时长',minutes(t.avg_duration_minutes)]]);
    if(id==='get_periodic_training_summary')rowActions(out,go('render_periodic_training_poster',args,'生成本期海报'));
  }
  if(r.strategy?.event){
    const e=r.strategy.event;
    brief(out,e.name,join([e.event_date,e.distance_km+' km',minutes(r.strategy.target_finish_min)]));
  }
  if(r.plan?.carbohydrate_g_per_hour){
    const p=r.plan;
    metrics(out,[['碳水参考',p.carbohydrate_g_per_hour.join(' – ')+' g/h'],['演练饮水量',p.fluid_ml_per_hour==null?'未提供':p.fluid_ml_per_hour[0]+' ml/h'],['演练钠摄入',p.sodium_mg_per_hour==null?'未提供':p.sodium_mg_per_hour[0]+' mg/h']]);
  }
  if(Array.isArray(r.sports)&&id==='get_training_load_context'){
    for(const s of r.sports)metrics(out,[[val(s.sport),s.sessions_7d+' 次'],['近 7 天时长',minutes(s.minutes_7d)],['近 7 天里程',km(s.distance_m_7d)],['可比负荷',s.load_7d]]);
  }
  if(id==='get_sport_progress_context')progress(out,r.sports);
  if(id==='get_recent_check_ins'){
    if(!r.check_ins.length)brief(out,'近 '+r.window_days+' 天尚未签到','缺失签到的日子，恢复情况未知。');
    for(const item of r.check_ins){
      const b=brief(out,calendarStamp(item.occurred_at,zone));
      const scores=Object.entries(item.responses).map(([k,v])=>[keyName(k),val(v,k)]);
      metrics(b,scores);
    }
    rowActions(out,go('preview_check_in'));
  }
  if(r.recommended_option)brief(out,r.day+' · 建议'+val(r.recommended_option),'记录今天的选择不会改写原有课表。');
  if(id==='preview_training_decision'&&r.planned_sessions?.length)decisionChoices(out,r,go);
  if(Array.isArray(r.decisions)){
    for(const d of r.decisions.filter(d=>d.is_current)){
      const b=brief(out,join([d.day,val(d.selected_option)]),d.feedback?'已记录反馈':'待补反馈');
      rowActions(b,go('record_decision_outcome',{decision_id:d.decision_id,expected_revision:d.feedback?.revision??0},'记录反馈'));
    }
  }
  if(r.preferences&&id==='get_training_preferences'){
    const b=brief(out,Object.keys(r.preferences).length?'已保存的排课偏好':'暂未保存偏好','只修改你选择的项目。');
    b.append(report(r.preferences));rowActions(b,go('preview_training_preferences',{},'调整偏好'));
  }
  if(id==='get_sync_status'){
    for(const p of r.policies||[])brief(out,val(p.source),join([p.enabled?'已启用':'已暂停',p.interval_minutes+' 分钟',p.last_run?val(p.last_run.status,'status'):'暂无同步记录']));
    rowActions(out,go('run_sync_now',{},'核对设备同步'),go('get_device_connection_status',{},'设备连接'));
  }
  if(r.notifications)for(const t of r.notifications){
    const b=brief(out,t.title,t.message||t.body);rowActions(b,go('mark_notification_read',{notification_id:t.notification_id},'核对已读'));
  }
  if(Array.isArray(r.activities)&&id==='list_activities'){
    out.append(n('p','note',join([r.calendar_date,r.timezone,'显示 '+r.activities.length+' / '+r.total_count+' 条',r.total_count>r.activities.length?'可指定日期或增加显示数量':null])));
    for(const a of r.activities){
      const b=brief(out,activity({...a,...a.metrics,date:calendarStamp(a.occurred_at,r.timezone)}),a.name);
      if(a.record_id)rowActions(b,go('analyze_session',{record_id:a.record_id},'专项分析'),go('get_activity_detail',{record_id:a.record_id},'活动详情'));
    }
  }
  if(id==='get_activity_detail'){
    const b=brief(out,activity({...r.metrics,date:calendarStamp(r.occurred_at,zone)}),'已存 '+r.total_recorded_laps+' 条设备分段');
    b.append(report(r.metrics));
    rowActions(b,go('analyze_session',{record_id:r.record_id},'专项分析'),go('get_activity_segment_page',{record_id:r.record_id},'逐段查看'));
  }
  if(id==='analyze_session')sessionReport(out,r,go);
  if(id==='get_activity_segment_page')segmentPage(out,r,args,go);
  if(Array.isArray(r.data_gaps)&&r.data_gaps.length)out.append(n('p','note','数据缺口 · '+r.data_gaps.map(v=>val(v)).join('、')));
}

window.renderWorkbench=(catalog,data,api,initial,refreshData,prefill={})=>{
  const main=document.getElementById('main');
  const tools=new Map(catalog.map(t=>[t.name,t]));
  const extra=catalog.filter(t=>!titles[t.name]);
  if(extra.length)sections['其他功能']=Object.fromEntries(extra.map(t=>[t.name,t.name]));
  const root=n('div','wb');
  main.replaceChildren(root);
  const head=n('div','row head'),left=n('div','title');
  left.append(n('h1','','全部功能'),n('span','',catalog.length+' 项本机工具 · 写入前由你确认'));
  const search=n('input','wb-search');search.type='search';search.placeholder='搜索签到、补给、海报…';search.setAttribute('aria-label','搜索训练功能');
  head.append(left,search);root.append(head);
  const panel=n('div','wb-panel'),nav=n('div','wb-tabs'),menu=n('div','wb-menu'),right=n('div','panel wb-stage');
  root.append(nav,panel);panel.append(menu,right);
  let active=initial||'preview_check_in',group=Object.keys(sections).find(k=>sections[k][active])||Object.keys(sections)[0],epoch=0;
  function list(){
    const query=search.value.trim().toLowerCase();nav.replaceChildren();menu.replaceChildren();
    for(const [key,items] of Object.entries(sections)){
      const tab=btn(key,()=>{group=key;search.value='';open(Object.keys(items)[0])},'wb-tab');
      tab.setAttribute('aria-pressed',String(!query&&key===group));nav.append(tab);
      if(!query&&group!==key)continue;
      for(const [id,title] of Object.entries(items)){
        if(!tools.has(id)||query&&!(title+key+id).toLowerCase().includes(query))continue;
        const choice=btn(title,()=>{group=key;open(id)},'wb-item');
        choice.dataset.tool=id;choice.setAttribute('aria-pressed',String(active===id));
        choice.append(n('span','',tools.get(id).annotations.readOnlyHint?'›':'核对'));
        menu.append(choice);
      }
    }
    if(!menu.children.length)menu.append(n('p','muted','没有匹配项，请换个关键词。'));
  }
  search.oninput=list;
  const call=body=>api('workbench',body);
  const lookup=async (name,args={})=>(await call({name,arguments:args})).result;
  async function choices(spec){
    const keys=Object.keys(spec.inputSchema.properties),options={},context={choices:options};
    if(spec.name==='run_sync_now'){
      context.sources=(await api('personal')).devices.filter(d=>d.policy?.enabled).map(d=>d.label);
    }
    if(keys.includes('goal_id')||keys.includes('plan_id')){
      const result=await lookup('list_goals');
      options.goal_id=result.goals.map(g=>({value:g.goal_id,label:join([goalTitle(g),g.deadline])}));
    }
    if(keys.includes('plan_id')||spec.name==='list_training_plans'){
      context.planRows=(await call({choices:'training-plans'})).plans;
      options.plan_id=context.planRows.map(p=>({
        value:p.plan_id,label:join([planTitle(p),options.goal_id?.find(g=>g.value===p.goal_id)?.label,val(p.status)])
      }));
      options.session_id=[];
    }
    if(keys.includes('decision_id')){
      const {decisions}=await lookup('list_training_decisions',{limit:20});
      options.decision_id=decisions.filter(d=>d.is_current).map(d=>({
        value:d.decision_id,label:join([d.day,val(d.selected_option),d.feedback?'已有反馈':'待补反馈']),
        revision:d.feedback?.revision??0
      }));
    }
    if(keys.includes('notification_id')){
      const {notifications}=await lookup('list_notifications');
      options.notification_id=notifications.map(d=>({value:d.notification_id,label:join([d.title,d.created_at])}));
    }
    if(['preview_plan','preview_plan_blocks','preview_plan_update'].includes(spec.name)){
      context.prefs=(await lookup('get_training_preferences')).preferences;
      context.notes=await lookup('list_training_memory',{days:90,limit:50});
    }
    return context;
  }
  const go=(id,args={},caption=titles[id])=>btn(caption,()=>{search.value='';open(id,args);right.scrollIntoView({block:'start'})});
  function showContext(id,host,context){
    if(id==='propose_goal')rowActions(host,go('list_open_planning_drafts',{},'继续已有草案'),go('list_goals',{},'查看已有目标'));
    const {choices,prefs,notes,planRows}=context;
    if(prefs){
      const b=brief(host,'已保存的排课偏好',Object.keys(prefs).length?'本次填写的安排优先于历史偏好。':'暂无已保存的结构化偏好。');
      if(Object.keys(prefs).length)b.append(report(prefs));
      const items=(notes?.items||notes?.memories||[]).filter(m=>m.kind==='preference'||m.type==='preference');
      if(items.length)collectDetails(b,'近 90 天偏好笔记 · 仅供核对',items);
      rowActions(b,go('preview_training_preferences',{},'编辑偏好'),go('list_training_memory',{},'训练笔记'));
    }
    if(['preview_plan','preview_plan_blocks','preview_goal_change'].includes(id)&&choices.goal_id?.length===0){
      const b=brief(host,'请先确认一个目标','确认后即可直接选择目标，不需要抄写编号。');
      rowActions(b,go('propose_goal'),go('list_open_planning_drafts'));
    }
    if(planRows?.length===0&&id!=='list_training_plans'){
      const b=brief(host,'尚未确认训练课表','批准课表后，就能选择对应的课次。');rowActions(b,go('preview_plan'),go('list_open_planning_drafts'));
    }
    if(id==='list_training_plans'&&planRows?.length){
      const d=n('details','wb-more'),body=n('div','wb-block');
      d.append(n('summary','','浏览全部已保存版本 · '+planRows.length),body);
      let count=0;
      const more=btn('显示更早的版本',()=>fill());
      function fill(){
        more.remove();for(const p of planRows.slice(count,count+10))course(body,p,go);
        count+=10;if(count<planRows.length)body.append(more);
      }
      d.ontoggle=()=>{if(d.open&&!count)fill()};host.append(d);
    }
  }
  async function open(id,seed={}){
    const spec=tools.get(id),ticket=++epoch;
    group=Object.keys(sections).find(k=>sections[k][id])||group;
    active=id;list();right.replaceChildren();
    if(!spec||confirmations[id]){
      right.append(n('p','note','请从对应的预览进入确认。'));return;
    }
    const readOnly=spec.annotations.readOnlyHint;
    const intro=n('div','row');
    intro.append(n('h2','',titles[id]||id),n('small','',readOnly?'本机查看':'先核对，再执行'));
    right.append(intro);
    if(help[id])right.append(n('p','note',help[id]));
    if(id.includes('running_form'))right.append(n('p','note','视频请先用本机命令 athlete-growth running-form-stage 暂存。分析使用本机的任务编号，完成后清理暂存原片。'));
    const form=n('form','wb-form'),message=n('p','danger'),out=n('div','wb-out'),contextHost=n('div','wb-context');
    message.setAttribute('role','alert');out.setAttribute('aria-live','polite');
    right.append(contextHost,form,message,out);
    const valid=()=>epoch===ticket&&root.isConnected;
    let context={choices:{}};
    try{context=await choices(spec)}catch{message.textContent='部分本机资料未能读取，请核对后重试。'}
    if(!valid())return;
    showContext(id,contextHost,context);
    if(id==='run_sync_now'){
      if(!context.sources?.length){
        const row=brief(contextHost,context.sources?'尚未启用设备同步策略':'未能核对设备同步策略',
          '首次使用请先登录和导入。按日期查询的来源可从接入指南进入。');
        rowActions(row,btn('接入指南',()=>Journey.connect()),go('get_sync_status'));
        return;
      }
      brief(contextHost,'将同步的来源',context.sources.join('、'));
    }
    const fields=trainingFields(spec,{...data,...context},seed);
    const submit=n('button','primary',readOnly?id.startsWith('preview_')?'查看预览':'查看结果':'核对操作');
    submit.type='submit';form.append(fields.element,submit);
    function clear(){message.textContent='';out.replaceChildren()}
    form.oninput=clear;
    form.onsubmit=e=>{e.preventDefault();clear();try{send({name:id,arguments:fields.read()})}catch(err){message.textContent=err.message}};
    const resume=d=>send({resume:{draft_id:d.proposal_id||d.preview_id,revision:d.revision}});
    async function send(body,automatic=false){
      const action=body.name||out.dataset.pending;
      if(submit.disabled||!valid())return;
      form.inert=true;submit.disabled=true;message.textContent='';
      const waiting=n('p','muted','正在处理…');out.replaceChildren(waiting);
      let response;
      try{
        response=await call(body);
        if(body.token)await refreshData();
        if(!valid())return;
        clear();out.dataset.pending=response.name;
        const a=body.arguments||{},r=response.result;
        if(response.pending){
          const header=n('h3','warning','请核对这次操作 · 尚未执行');
          out.append(header,n('p','note',titles[action]+'，确认仅本次有效。取消或更改后需要重新预览。'));
          if(response.preview){
            if(response.preview.plan?.sessions)course(out,response.preview.plan);
            out.append(report(response.preview,0,true));
          }
          const args=Object.entries(response.arguments||{}).filter(([k])=>!isMeta(k));
          if(args.length)out.append(n('h3','','本次填写'),report(Object.fromEntries(args),0,true));
          const refs=Object.entries(response.arguments||{}).filter(([k])=>isMeta(k));
          if(refs.length)collectDetails(out,'记录编号与预览校验',Object.fromEntries(refs),true);
          const controls=n('div','buttons');
          const isDraft=action==='propose_goal'||action==='preview_goal_change'||action.startsWith('preview_plan')&&!action.endsWith('execution');
          const confirm=btn(isDraft?'确认保存草案':'确认执行',()=>send({token:response.token,consent:true}),'primary');
          confirm.id='wbConfirm';
          controls.append(btn('取消',()=>{clear();if(form.hidden||body.name?.startsWith('confirm_goal')||body.name==='confirm_plan')rowActions(out,go('list_open_planning_drafts'),go('propose_goal',{},'另建目标'))}),confirm);out.append(controls);
        }else{
          const heading=r.blocked?'暂不可执行':r.missing_fields?.length?'草案待补充':
            body.token?'执行结果 · '+titles[response.name]:response.next?'请核对预览':'查看结果';
          out.append(n('h3','accent',heading));
          if(response.name==='confirm_training_memory'&&(r.saved||r.already_recorded)){
            if(r.kind==='activity'&&r.record_id){
              rowActions(out,btn('查看这次训练',()=>route('analysis',r.record_id),'primary'));
            }else if(r.kind==='body_status'){
              const stamp=form.querySelector('[name="occurred_at"]')?.value?.slice(0,10);
              rowActions(out,btn('回看当天身体数据',()=>route('health',stamp),'primary'));
            }else rowActions(out,btn('查看档案与偏好',()=>route('profile')));
          }
          if(response.image){
            const img=n('img','wb-image');img.alt=titles[response.name];img.src='data:image/png;base64,'+response.image;
            const link=n('a','','保存到本机');link.href=img.src;link.download='Trimate.png';out.append(img,link);
          }
          const before=out.children.length;
          showSummary(out,response.name,r,a,go,resume,data.timezone);
          if(out.children.length===before)out.append(report(r));
          else collectDetails(out,'完整记录与计算依据',r,Boolean(response.next||r.blocked||r.risk||r.safety||r.data_gaps?.length||r.strategy||r.plan?.carbohydrate_g_per_hour));
          if(response.next){
            const next=response.next;
            let opt;
            if(next.name==='confirm_training_decision'){
              opt=n('select','');opt.setAttribute('aria-label','选择训练决策');opt.add(new Option('请主动选择',''));
              for(const o of r.options||[])opt.add(new Option(val(o.id)+' · '+val(o.description),o.id));
              out.append(opt);
            }
            const button=btn('核对并继续 · '+titles[next.name],()=>{
              if(opt&&!opt.value){message.textContent='请先选择一项决策。';opt.focus();return}
              send({name:next.name,arguments:{...next.arguments,...(opt?{selected_option:opt.value}:{})}});
            },'primary');
            button.id='wbNext';out.append(button);
          }
          if(id==='propose_goal'&&body.token&&r.proposal_id){
            form.hidden=true;
            rowActions(out,go('propose_goal',{},'另建目标'),go('list_open_planning_drafts',{},'查看草案'));
          }
        }
        if(!automatic)out.scrollIntoView({block:'start'});
      }catch(err){
        if(valid()){
          out.replaceChildren();
          const hint=response&&body.token?'操作已返回，请回查记录，勿重复提交。':
            body.token?' 请先回查记录，系统不会自动重试。':'';
          message.textContent=err.message+hint;
          if(id==='propose_goal'&&form.hidden||body.resume||action?.startsWith('confirm_')&&['confirm_goal','confirm_goal_change','confirm_plan'].includes(action)){
            rowActions(out,go('list_open_planning_drafts'));
          }
        }
      }finally{form.inert=false;submit.disabled=false}
    }
    const required=spec.inputSchema.required||[];
    const direct=readOnly && /^(get_|list_|review_|analyze_session|compare_plan_actual)/.test(id);
    if(direct&&required.every(k=>seed[k]!=null)){
      try{
        const args=fields.read();
        if(valid())await send({name:id,arguments:args},true);
        submit.textContent='重新查看';
      }catch(err){message.textContent=err.message}
    }
  }
  open(active,prefill||{});
};
})();
