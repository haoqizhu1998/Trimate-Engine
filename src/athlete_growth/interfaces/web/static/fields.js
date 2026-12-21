/* Local workbench. The same schema that validates a tool defines its form. */
(() => {
  'use strict';
  const labels = window.trainingLabels = {
    date:'日期', day:'快捷日期', days:'近多少天', weeks:'周数', start_date:'开始日期', end_date:'截止日期',
    goal_id:'目标编号', proposal_id:'目标草稿编号', idea:'目标想法', goal_type:'目标类型', title:'标题',
    revision:'版本号', expected_revision:'当前版本号', priority:'优先级', deadline:'目标期限', target_metric:'目标指标和单位',
    target_value:'目标值', action:'操作', reason:'原因', preview_id:'预览编号', preview_hash:'预览校验值',
    available_minutes_by_weekday:'每天可用时间（分钟）', max_weekly_minutes:'每周最多训练（分钟）',
    sport:'运动项目', sports:'多项目训练', focus_sport:'重点项目', unavailable_weekdays:'不能训练的日子',
    preferred_quality_weekday:'质量课首选日期', preferred_long_weekday:'长课首选日期',
    aerobic_mixing:'穿插其他项目的有氧课', use_saved_preferences:'使用已保存的偏好',
    requested_sessions:'自定七天课表', focus_sequence:'重点项目轮换顺序', plan_id:'计划编号',
    session_id:'课次编号', new_date:'改到哪一天', new_sport:'改练项目', new_duration_min:'改后时长（分钟）',
    session_date:'训练日期', session_order:'当天顺序', session_type:'课型', objective:'本节目标', brick_id:'骑跑组合编号',
    query:'想查询的训练方法', related_queries:'相关问题', topic:'主题', max_chars:'最多字符', limit:'最多返回条数',
    record_id:'选择活动', activity_id:'对应活动', source_activity_id:'测试活动', offset:'从第几条开始（从 0 计）',
    aerobic_context:'有氧跑目标与反馈', target_pace_min_per_km:'最快目标配速（分钟/公里）',
    target_pace_max_per_km:'最慢目标配速（分钟/公里）', target_hr_min_bpm:'心率下限（bpm）',
    target_hr_max_bpm:'心率上限（bpm）', main_start_sec:'主段开始（秒）', main_end_sec:'主段结束（秒）',
    target_duration_min:'目标时长（分钟）', target_distance_m:'目标距离（米）', target_source:'目标来源', talk_test:'交谈感受',
    value:'测试值', tested_on:'测试日期', protocol:'测试方式', cycle_type:'统计周期', anchor_date:'周期内的日期',
    kind:'记录类型', occurred_at:'记录时间', fields:'记录内容', changes:'修改偏好', key_session_pattern:'关键课安排',
    job_id:'本机视频任务编号', status:'完成状态', rpe:'主观用力程度（RPE）', pain_after:'训练后疼痛',
    fatigue:'疲劳程度', soreness:'肌肉酸痛', pain:'疼痛程度', mood:'心情', motivation:'训练意愿',
    illness:'有生病或不适症状', work_stress:'工作压力', travel:'有出行', alcohol:'有饮酒',
    body_area:'身体部位', started_on:'开始出现的日期', swelling:'有肿胀', normal_daily_function:'日常活动正常',
    stable_days:'稳定天数', worsened_during_or_after:'活动中或之后有加重', pain_next_day:'次日疼痛',
    duration_min:'时长（分钟）', intensity:'强度', weight_kg:'体重（kg）', is_race:'比赛场景',
    temperature_c:'气温（°C）', sweat_rate_ml_per_hour:'出汗率（毫升/时）',
    rehearsed_fluid_ml_per_hour:'已演练饮水量（毫升/时）', rehearsed_sodium_mg_per_hour:'已演练钠摄入（毫克/时）',
    preferences:'饮食偏好', allergies:'过敏食物', declared_tested_carbs_g_per_hour:'已演练碳水摄入（克/时）',
    carbs_per_serving_g:'每份碳水（克）', available_servings:'可用份数', opportunity_times_min:'可补给时点（第几分钟）',
    event_name:'赛事名称', event_date:'比赛日期', distance_km:'距离（公里）', distance_m:'距离（米）',
    target_finish_min:'完赛目标（分钟）', elevation_gain_m:'累计爬升（米）', location:'地点', wind_kph:'风速（公里/时）',
    timezone_shift_hours:'时差（小时）', segments:'分项目标', course_context:'赛道情况', fueling:'补给安排',
    water_temperature_c:'水温（°C）', bike_elevation_gain_m:'骑行爬升（米）', run_elevation_gain_m:'跑步爬升（米）',
    stimulus_name:'刺激因素', outcome_name:'观察指标', samples:'成对样本', selected_option:'今天的选择',
    decision_id:'决策编号', completed:'已完成', effect:'训练效果', note:'备注', adaptation_id:'调整建议编号',
    notification_id:'通知编号', source:'设备来源', stress:'压力', sleep_hours:'睡眠时长（小时）',
    pain_area:'疼痛部位', avg_hr:'平均心率（bpm）', avg_power_w:'平均功率（W）'
  };
  const names = window.trainingValues = {
    running:'跑步', cycling:'骑行', swimming:'游泳', triathlon:'铁三', transition:'换项', other:'其他',
    sport:'运动', body:'身体', race:'比赛', replace:'替换', delete:'删除', skip:'跳过', shorten:'缩短',
    substitute:'换项目', move:'调整日期', analysis:'训练分析', load:'训练负荷', recovery:'恢复', planning:'计划',
    nutrition:'补给', running_form:'跑姿', execution:'执行', today:'今天', yesterday:'昨天',
    user_declared:'本人提供', confirmed_plan:'已确认计划', recorded_test:'已记录测试',
    comfortable:'轻松交谈', strained:'交谈吃力', unknown:'不确定', field_test:'实地测试', lab_test:'实验室测试',
    race_result:'比赛成绩', user_estimate:'个人估计', week:'周', '4weeks':'四周', month:'月', quarter:'季度', year:'年',
    activity:'手动训练', body_status:'身体状态', goal_note:'目标想法', preference:'偏好笔记',
    focus_blocks:'分阶段聚焦', mixed:'混合安排', completed:'完成', partial:'部分完成', skipped:'跳过',
    substituted:'替代完成', easy:'轻松', moderate:'中等', hard:'较高', usual:'照常', pause:'暂停',
    better:'好转', same:'无变化', worse:'变差', suunto:'松拓', zepp:'华米 Zepp', 'huawei-health':'华为运动健康',
    'apple-health':'苹果健康', aerobic:'有氧', quality:'质量课', long:'长距离', brick:'骑跑转换',
    true:'是', false:'否', null:'清除此项偏好'
  };
  const hints = {
    anchor_date:'留空使用档案中的今天。', proposal_id:'继续修改草稿时填写。', limit:'留空使用系统默认值。',
    available_minutes_by_weekday:'空白表示未知，0 表示没有可用时间。', max_weekly_minutes:'自动排课时必填。',
    changes:'只选需要修改的项目。留空保留原值，选择“清除此项偏好”才会清除。',
    requested_sessions:'仅在指定完整课表时添加。每节至少填时长或距离。骑跑组合需同日先骑后跑，使用相同组合编号。',
    focus_sequence:'每个项目对应一周，按添加顺序循环。', use_saved_preferences:'留空时沿用已保存的偏好。',
    aerobic_context:'仅填写本人明确提供或已有记录的数值。主段起止时间从第一条设备记录开始计算，需成对填写。',
    value:'跑步填阈值配速（分钟/公里），骑行填 FTP（W），游泳填 CSS（分钟/百米）。5 分 30 秒填 5.5。',
    opportunity_times_min:'从开始计时，按先后顺序填写，多个分钟数用逗号分隔。', related_queries:'每行一个问题，最多 3 个。',
    preferences:'每行一项。', allergies:'每行一项。', samples:'每行填一对数值，先刺激因素，再观察指标，中间用逗号隔开。共 3–100 行。',
    fields:'请选择记录类型后填写。', job_id:'请使用本机暂存视频后得到的任务编号。', mood:'分数越高，心情越好。',
    motivation:'分数越高，训练意愿越强。', sports:'单项和多项只选一种。多项至少勾选两个项目。',
    segments:'单项比赛填一个赛段。铁三依次填写游泳、换项、骑行、换项、跑步，换项不填距离。'
  };
  const weekdays = [...'一二三四五六日'].map(d => '周' + d);
  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function button(name, onClick) {
    const node = el('button','outline',name);
    node.type = 'button';
    node.onclick = onClick;
    return node;
  }
  function fail(node, message) {
    for (let p = node; p; p = p.parentElement) if (p.tagName === 'DETAILS') p.open = true;
    const input = node.matches('input,textarea,select') ? node : node.querySelector('input,textarea,select,button');
    input?.focus();
    throw new Error(message);
  }
  // Convert a wall time in the profile's IANA time zone without using the browser's offset.
  function localTime(zone) {
    const fmt = new Intl.DateTimeFormat('en-GB', {
      timeZone:zone, year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',
      hourCycle:'h23'
    });
    const local = instant => {
      const {year, month, day, hour, minute, second} = Object.fromEntries(
        fmt.formatToParts(instant).map(p => [p.type,p.value]));
      return year+'-'+month+'-'+day+'T'+hour+':'+minute+':'+second;
    };
    const iso = (text, input) => {
      const target = text.length === 16 ? text+':00' : text;
      const utc = Date.parse(target+'Z'), matches = new Set();
      for (const shift of [-86400000, 0, 86400000]) {
        const probe = utc + shift;
        const offset = Date.parse(local(probe)+'Z') - probe;
        const candidate = utc - offset;
        if (local(candidate) === target) matches.add(candidate);
      }
      if (matches.size !== 1) fail(input,'该时间在档案时区中不存在或重复，请更换时间。');
      const offsetMin = (utc - [...matches][0]) / 60000;
      if (!Number.isInteger(offsetMin)) fail(input,'该时区的历史偏移不能用于此时间。');
      const pad = n => String(n).padStart(2,'0');
      return target + (offsetMin < 0 ? '-' : '+') +
        pad(Math.floor(Math.abs(offsetMin) / 60)) + ':' + pad(Math.abs(offsetMin) % 60);
    };
    return {local,iso};
  }

  function memorySchema(kind) {
    const num = {type:'number',minimum:0}, score = {type:'integer',minimum:0,maximum:10};
    const note = {type:'string',maxLength:500};
    const obj = {type:'object',properties:{note},required:['note']};
    if (kind === 'activity') {
      obj.properties = {
        sport:{type:'string',enum:['running','cycling','swimming','triathlon','other']},
        duration_min:num, distance_m:num, avg_hr:num, avg_power_w:num, rpe:score, note
      };
      obj.required = ['sport'];
    }
    if (kind === 'body_status') {
      obj.properties = {fatigue:score,pain:score,soreness:score,stress:score,sleep_hours:{...num,maximum:24},
        illness:{type:'boolean'},pain_area:{type:'string',maxLength:80},note};
      obj.required = [];
    }
    return obj;
  }

  window.trainingFields = (schema, data, prefill = {}) => {
    const root = el('div','tf-fields');
    const formName = schema.name;
    const spec = {...schema.inputSchema,properties:{...schema.inputSchema.properties}};
    const revision = formName==='propose_goal' && prefill.proposal_id;
    if (formName==='propose_goal') {
      delete spec.properties.proposal_id;
      delete spec.properties.expected_revision;
      if (!revision) spec.required = ['idea'];
      if (revision) root.append(el('div','tf-wide tf-revising','继续编辑原草案 · 第 '+prefill.expected_revision+' 版'));
    }
    // Structural edits and use of "now" must invalidate the previous write preview.
    root.addEventListener('click',e=>{
      if(e.target.closest('button'))root.dispatchEvent(new Event('input',{bubbles:true}));
    });
    // The check-in handler maps omitted context flags to false and stress to 0.
    // Ask for these explicitly instead of silently writing observations.
    if (['preview_check_in','confirm_check_in'].includes(formName)) {
      spec.required = [...new Set([...(spec.required || []),'work_stress','travel','alcohol'])]
        .filter(k => Object.hasOwn(spec.properties, k));
      const note = el('p','tf-wide muted small',
        '签到会记录工作压力、出行和饮酒情况，请逐项填写。只想记下部分感受时，可在训练笔记中选择身体状态。');
      root.append(note);
    }
    const choices = data.choices || {};
    function scalar(host, key, rule, required, value, caption) {
      const type = Array.isArray(rule.type) ? rule.type[0] : rule.type;
      const nullable = Array.isArray(rule.type) && rule.type.includes('null');
      const isWeekday = key === 'preferred_quality_weekday' || key === 'preferred_long_weekday';
      let options = rule.enum?.map(value => [value, names[value] || String(value)]);
      if (isWeekday) options = weekdays.map((s,i) => [i,s]);
      if (type === 'boolean') options = [[true,'是'],[false,'否']];
      if (key === 'sport' && formName === 'preview_race_strategy') options = [['running','跑步']];
      if (nullable && !options.some(o => o[0] === null)) options.push([null,names.null]);
      if (['activity_id','record_id','source_activity_id'].includes(key)) {
        options = (data.activities || []).map(a => [a.id,[a.date,a.time,names[a.sport] || '其他',
          Number.isFinite(a.distance_m) ? (a.distance_m/1000).toFixed(2)+' km' : '',
          Number.isFinite(a.duration_min) ? Math.round(a.duration_min)+' 分' : ''].filter(Boolean).join(' · ')]);
      } else if (Array.isArray(choices[key]) && (choices[key].length || key==='session_id')) {
        options = choices[key].map(o => [o.value,o.label]);
      }
      let node, parse;
      if (options?.length || key==='session_id' && options) {
        node = el('select');
        node.add(new Option(required ? '请选择' : nullable ? '保持原值' : '未选择',''));
        if (value !== undefined && !options.some(o => o[0] === value) && key.endsWith('_id')) {
          options.push([value,String(value)]);
        }
        for (const [v, text] of options) node.add(new Option(text,String(v)));
        if (value !== undefined) node.value = String(value);
        parse = s => {
          if (key==='session_id') return s;
          const option = options.find(o => String(o[0]) === s);
          if (!option) fail(node,'请重新选择“'+caption+'”。');
          return option[0];
        };
      } else if (type === 'number' || type === 'integer') {
        node = el('input');
        node.type = 'number';
        node.step = type === 'integer' ? '1' : 'any';
        if (rule.minimum !== undefined) node.min = rule.minimum;
        if (rule.maximum !== undefined) node.max = rule.maximum;
        if (rule.minimum !== undefined && rule.maximum !== undefined) node.placeholder = rule.minimum+' – '+rule.maximum;
        else if (rule.exclusiveMinimum !== undefined) node.placeholder = '大于 '+rule.exclusiveMinimum;
        if (value !== undefined) node.value = value;
        parse = s => {
          const num = Number(s);
          if (!Number.isFinite(num) || (type === 'integer' && !Number.isSafeInteger(num)) ||
              num < rule.minimum || num > rule.maximum || num <= rule.exclusiveMinimum) {
            fail(node,'请检查“'+caption+'”的数值范围和单位。');
          }
          return num;
        };
      } else if (rule.format === 'date-time') {
        const tz = localTime(data.timezone);
        node = el('input');
        node.type = 'datetime-local';
        node.step = '1';
        node.value = tz.local(value ? new Date(value) : new Date());
        const original = node.value;
        parse = s => value && s === original ? value : tz.iso(s,node);
      } else {
        node = el(['idea','note','query','reason'].includes(key) ? 'textarea' : 'input');
        if (rule.format === 'date') node.type = 'date';
        if (rule.maxLength) node.maxLength = rule.maxLength;
        if (rule.minLength) node.minLength = rule.minLength;
        if (rule.pattern) node.pattern = rule.pattern;
        if (value !== undefined) node.value = value;
        parse = s => s;
      }
      const group = el('label','tf-input');
      node.name = key;
      node.autocomplete = 'off';
      node.setAttribute('aria-required',String(required));
      if (node.tagName === 'TEXTAREA' || key === 'occurred_at' || key.endsWith('_id') && options?.length) {
        group.classList.add('tf-wide');
      }
      const selectTitles={plan_id:'选择课表',session_id:'选择对应课次',goal_id:'选择目标',
        decision_id:'选择决策',notification_id:'选择通知'};
      if(node.tagName==='SELECT' && selectTitles[key])caption=selectTitles[key];
      group.append(el('span','tf-label',caption + (required ? ' *' : '')),node);
      const tip = key === 'occurred_at' ? '按档案时区 '+data.timezone+' 记录。' :
        key === 'focus_sequence' ? '' : hints[key];
      if (tip) group.append(el('small','',tip));
      if (key === 'occurred_at') group.append(button('现在',e => {
        e.preventDefault();
        node.value = localTime(data.timezone).local(new Date());
      }));
      host.append(group);
      return () => {
        if(node.disabled)return undefined;
        if (!node.validity.valid) fail(node,'请检查“'+caption+'”的格式和范围。');
        const s = node.value.trim();
        if (!s) return undefined;
        return parse(s);
      };
    }

    function list(host, key, rule, value, caption) {
      const item = rule.items;
      function checked(values) {
        if (!values.length) return undefined;
        if (values.length < rule.minItems || values.length > rule.maxItems) {
          fail(host,'请检查“'+caption+'”的数量。');
        }
        return values;
      }
      if (key === 'unavailable_weekdays' || key === 'sports') {
        const row = el('div','tf-chips');
        const choices = key === 'sports' ? item.enum : weekdays.map((s,i) => i);
        const entries = choices.map(v => {
          const label = el('label'), box = el('input');
          box.type = 'checkbox';
          box.name = key;
          box.value = v;
          box.checked = value?.includes(v) || false;
          label.append(box, el('span','',key === 'sports' ? names[v] : weekdays[v]));
          row.append(label);
          return {box,v};
        });
        host.append(row);
        return () => checked(entries.filter(e => e.box.checked).map(e => e.v));
      }
      if (item.type === 'object' || item.enum) {
        const entries = [];
        const cards = el('div','tf-cards');
        const newButton = button('＋ 添加'+(key === 'segments' ? '赛段' : key === 'focus_sequence' ? '项目' : '课次'),() => add());
        const renumber = () => {
          newButton.disabled = entries.length >= rule.maxItems;
          entries.forEach((entry,i) => entry.heading.textContent = '第 '+(i+1)+' 项');
        };
        function add(values) {
          const card = el('div','tf-card'), row = el('div','row'), heading = el('strong');
          const fields = el('div','tf-grid');
          row.append(heading,button('移除',() => {
            entries.splice(entries.indexOf(entry),1);
            card.remove();
            renumber();
          }));
          card.append(row,fields);
          cards.append(card);
          const read = item.type === 'object' ? object(fields,item,values || {}) :
            scalar(fields,key,item,true,values,'项目');
          const entry = {heading,read,card};
          entries.push(entry);
          renumber();
        }
        host.append(cards,newButton);
        if (value?.length) value.forEach(add);
        else if (rule.minItems && key === 'segments') add();
        if (key === 'segments') {
          const tri = button('填入铁三顺序',() => {
            const inputs = [...cards.querySelectorAll('input,select')];
            if (inputs.some(n => n.value) && !confirm('用铁三顺序替换当前赛段？已填的赛段内容会被清除。')) return;
            entries.length = 0;
            cards.replaceChildren();
            host.closest('.tf-fields').querySelector('[name="sport"]').value = 'triathlon';
            for (const sport of ['swimming','transition','cycling','transition','running']) add({sport});
          });
          host.append(tri);
        }
        return () => checked(entries.map(({read,card}) => {
          const result = read();
          if (result === undefined) fail(card,'请填写项目或移除空行。');
          if (key === 'segments' && ((result.sport === 'transition') === (result.distance_km !== undefined))) {
            fail(card,'换项不填距离，其他赛段需填写距离。');
          }
          return result;
        }));
      }
      const node = el('textarea');
      node.setAttribute('aria-label',caption);
      node.name = key;
      node.rows = key === 'samples' ? 5 : 2;
      const isSamples = key === 'samples';
      if (isSamples) node.placeholder = '10, 5\n12, 6\n15, 4';
      if (value) node.value = value.map(v => Array.isArray(v) ? v.join(', ') : v).join('\n');
      host.append(node);
      if (key === 'opportunity_times_min') {
        const row = el('label','tf-no-supply');
        const box = el('input');
        box.type = 'checkbox';
        node.disabled = box.checked = Array.isArray(value) && !value.length;
        box.onchange = () => { node.disabled = box.checked; };
        row.append(box,el('span','','全程没有可补给时点'));
        host.append(row);
      }
      return () => {
        if (node.disabled) return [];
        const s = node.value.trim();
        if (!s) return undefined;
        if (item.type === 'integer') {
          const nums = s.split(/[\s,，、]+/).map(Number);
          if (!nums.every((n,i) => Number.isSafeInteger(n) && n >= item.minimum && (!i || n > nums[i-1]))) {
            fail(node,'时间点请填写递增且不重复的正整数。');
          }
          return checked(nums);
        }
        const lines = s.split('\n').map(s => s.trim()).filter(Boolean);
        if (isSamples) return checked(lines.map((line,i) => {
          const pair = line.split(/[\s,，]+/);
          if (pair.length !== 2 || !pair.every(v => v && Number.isFinite(Number(v)))) {
            fail(node,'样本第 '+(i+1)+' 行需要两个数值。');
          }
          return pair.map(Number);
        }));
        if (['preferences','allergies'].includes(key) && (lines.length > 20 || lines.some(s => s.length > 100))) {
          fail(node,'每行最多 100 字，最多 20 项。');
        }
        if (lines.some(s => s.length > item.maxLength)) fail(node,'单行字数超过限制。');
        return checked(lines);
      };
    }

    function object(host, rule, values, optional = false) {
      const required = rule.required || [];
      const fields = [];
      for (const [key, child] of Object.entries(rule.properties || {})) {
        const needed = required.includes(key);
        const name = labels[key] || weekdays[key] || key;
        const value = values[key];
        if (child.type !== 'array' && child.type !== 'object') {
          const read = scalar(host,key,child,needed,value,name);
          fields.push({key,read,element:host.lastElementChild});
          continue;
        }
        const collapsible = !needed && ['course_context','fueling','requested_sessions','aerobic_context'].includes(key);
        const element = el(collapsible ? 'details' : 'section','tf-group tf-wide');
        if (collapsible) element.open = Boolean(value);
        element.append(el(collapsible ? 'summary' : 'h3','',name + (needed ? ' *' : '')));
        if (hints[key]) element.append(el('p','muted small',hints[key]));
        const content = el('div');
        element.append(content);
        host.append(element);
        let read;
        if (child.type === 'array') {
          read = list(content,key,child,value,name);
        } else if (key === 'available_minutes_by_weekday') {
          content.className = 'tf-grid tf-week';
          const properties = Object.fromEntries(weekdays.map((_,i) => [i, child.additionalProperties]));
          read = object(content,{properties},value || {},true);
        } else if (key === 'fields') {
          const kind = host.querySelector('[name="kind"]');
          const views = new Map();
          function update() {
            const k = kind.value;
            element.querySelector('p').hidden = Boolean(k);
            if (k && !views.has(k)) {
              const box = el('div','tf-grid');
              const input = object(box,memorySchema(k),k === values.kind ? value || {} : {},false);
              views.set(k,{box,input});
            }
            content.replaceChildren(...(k ? [views.get(k).box] : []));
          }
          kind.addEventListener('change',update);
          update();
          read = () => views.get(kind.value)?.input();
        } else {
          content.className = 'tf-grid';
          read = object(content,child,value || {},!needed);
        }
        fields.push({key,read,element});
      }
      return () => {
        const result = {};
        for (const field of fields) {
          const v = field.read();
          if (v !== undefined) result[field.key] = v;
        }
        const keys = Object.keys(result);
        if (!keys.length && optional) return undefined;
        for (const key of required) {
          if (!Object.hasOwn(result,key)) {
            fail(fields.find(f => f.key === key).element,'请填写“'+labels[key]+'”。');
          }
        }
        if (keys.length < rule.minProperties) fail(host,'请至少修改一项偏好。');
        if (rule.anyOf && !rule.anyOf.some(r => r.required.every(k => keys.includes(k)))) {
          fail(host,'每节训练请至少填写时长或距离。');
        }
        return result;
      };
    }
    root.classList.add('tf-grid');
    const read = object(root,spec,prefill);
    const find = key=>root.querySelector('[name="'+key+'"]');
    const visibility = (key,show)=>{
      const input=find(key);
      if(!input)return;
      input.closest('.tf-input').hidden=!show;
      input.disabled=!show;
    };
    if(find('action')){
      const update = ()=>{
        const action=find('action').value;
        if(formName==='preview_goal_change'){
          for(const k of ['goal_type','title','priority','deadline','target_metric','target_value'])visibility(k,action==='replace');
        }else if(formName==='preview_plan_adjustment'){
          visibility('new_date',action==='move');
          visibility('new_sport',action==='substitute');
          visibility('new_duration_min',['shorten','substitute'].includes(action));
        }
      };
      find('action').addEventListener('change',update);update();
    }
    if(find('plan_id')&&find('session_id')?.tagName==='SELECT'&&data.planRows){
      const plan=find('plan_id'),session=find('session_id');
      const rebuild=id=>{
        const p=data.planRows.find(p=>p.plan_id===plan.value);
        const rows=p?.sessions||[];
        const options=rows.map(s=>new Option(
          [s.session_date,names[s.sport]||s.sport,names[s.session_type],
           s.duration_min?s.duration_min+' 分钟':'',s.distance_m?s.distance_m+' 米':'',
           s.session_order>1?'当天第 '+s.session_order+' 节':''].filter(Boolean).join(' · '),s.session_id));
        session.replaceChildren(new Option(!p?'请先选择课表':rows.length?'请选择课次':'课表内暂无课次',''),...options);
        if(id&&rows.some(s=>s.session_id===id))session.value=id;
      };
      plan.addEventListener('change',()=>rebuild());rebuild(prefill.session_id);
    }
    if(formName==='record_decision_outcome'&&find('decision_id')?.tagName==='SELECT'){
      const update=()=>{
        const value=choices.decision_id.find(c=>c.value===find('decision_id').value);
        find('expected_revision').value=value?.revision??'';
        find('expected_revision').readOnly=true;
      };
      find('decision_id').addEventListener('change',update);update();
    }
    if(formName==='preview_plan_execution'){
      const update=()=>visibility('activity_id',find('status').value!=='skipped');
      find('status').addEventListener('change',update);update();
    }
    if(formName==='preview_check_in'){
      for(const key of ['fatigue','soreness','pain','mood','motivation','work_stress','rpe']){
        const input=find(key),bar=el('div','tf-score');
        const track=el('div','tf-score-track');
        track.append(bar);input.after(track);
        const paint=()=>bar.style.width=(Math.max(0,Math.min(10,Number(input.value)||0))*10)+'%';
        paint();input.addEventListener('input',paint);
      }
    }
    return {
      element:root,
      read() {
        const result = read();
        const invalid = (key, message) => fail(root.querySelector('[name="'+key+'"]') || root,message);
        if (revision){
          result.proposal_id=prefill.proposal_id;
          result.expected_revision=prefill.expected_revision;
        }
        if(formName==='propose_goal'&&result.target_value!==undefined&&!result.target_metric)invalid('target_metric','请给目标值补上指标和单位。');
        if(formName==='preview_goal_change'&&result.action==='replace'){
          for(const key of ['goal_type','title','priority'])if(!result[key])invalid(key,'替换目标需要填写'+labels[key]+'。');
        }
        if(formName==='preview_plan_adjustment'){
          const key={shorten:'new_duration_min',move:'new_date',substitute:'new_sport'}[result.action];
          if(key&&!result[key])invalid(key,'请填写'+labels[key]+'。');
        }
        if(formName==='preview_check_in'&&Date.parse(result.occurred_at)>Date.now())invalid('occurred_at','签到时间不能晚于现在。');
        if (result.date && result.day) invalid('day','请选择指定日期或快捷日期中的一项。');
        if (result.start_date && result.end_date && result.start_date > result.end_date) {
          invalid('end_date','截止日期不能早于开始日期。');
        }
        if (spec.properties?.sports) {
          if (Boolean(result.sport) === Boolean(result.sports)) invalid('sport','请选择单项或多项中的一种。');
          if (!result.requested_sessions && !result.max_weekly_minutes) {
            invalid('max_weekly_minutes','自动排课需要填写每周可用时间上限。');
          }
        }
        if (result.aerobic_context) {
          const {main_start_sec:a, main_end_sec:b} = result.aerobic_context;
          if ((a === undefined) !== (b === undefined) || a >= b) {
            invalid('main_start_sec','主段起止时间需同时填写，结束时间应晚于开始时间。');
          }
        }
        if (result.fields) {
          if (result.kind === 'activity' && !result.fields.duration_min && !result.fields.distance_m) {
            invalid('duration_min','请填写时长或距离。');
          }
          if (!Object.keys(result.fields).length) invalid('kind','请至少填写一项观察或备注。');
        }
        if (result.segments) {
          const expected = result.sport === 'triathlon' ? 'swimming,transition,cycling,transition,running' : result.sport;
          if (result.segments.map(s => s.sport).join(',') !== expected) invalid('sport','赛段顺序与比赛项目不匹配。');
        }
        const opportunities = result.opportunity_times_min || result.fueling?.opportunity_times_min;
        const total = result.duration_min ?? result.segments?.reduce((sum,s) => sum + s.target_duration_min,0);
        if (opportunities?.some(n => n > total)) invalid('opportunity_times_min','补给时点不能超过总时长。');
        return result;
      }
    };
  };
})();
