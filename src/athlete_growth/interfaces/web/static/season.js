/* Local endurance coach. Dates are athlete-local ISO days, never browser-local instants. */
(() => {
  'use strict';
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
    '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
  }[c]));
  const disciplines = {running:'跑步', cycling:'骑行', swimming:'游泳'};
  const races = {...disciplines, triathlon:'铁三'};
  const sports = {...races, rest:'休息'};
  const modes = {race:'备赛', build:'提升能力', maintain:'保持状态'};
  const roles = {primary:'主赛', race:'认真比赛', check:'检验状态', experience:'体验', undecided:'待定'};
  const weather = {normal:'适宜', hot:'炎热', cold:'寒冷', unsafe:'不宜户外训练'};
  const parts = {swimming:'游泳', t1:'首次换项', cycling:'骑行', t2:'二次换项', running:'跑步'};
  const efforts = {unknown:'暂不评价', easy:'轻松', controlled:'可控', hard:'吃力', max:'竭尽全力', stopped:'中止'};
  const reasons = {'':'不填', time:'时间不足', fatigue:'疲劳', intensity:'强度过高', pain:'疼痛', choice:'主动调整', other:'其他'};
  const actions = {generate:'全周期计划', review:'复盘调整', replan:'本周重排', add:'新增课程',
    edit:'手动改课', feedback:'课后反馈', accept:'采纳建议', dismiss:'不采纳建议', undo:'撤销调整'};
  const weekdays = [...'一二三四五六日'].map(d => '周'+d);
  const daysFrom = (iso, n) => new Date(Date.parse(iso+'T00:00:00Z')+n*86400000).toISOString().slice(0,10);
  const dayName = iso => weekdays[(new Date(iso+'T00:00:00Z').getUTCDay()+6)%7];
  const md = iso => iso.slice(5).replace('-','/');
  const number = n => Number(n).toLocaleString('zh-CN',{maximumFractionDigits:3});
  const mins = n => Number.isFinite(n) ? number(n)+' 分钟' : '';
  const sport = key => Object.hasOwn(sports,key) ? sports[key] : '其他';
  const icon = key => {
    const id = Object.hasOwn(disciplines,key) ? key : key==='rest' ? 'moon' : 'wave';
    return `<svg class="sc-${id}" aria-hidden="true"><use href="#${id}"/></svg>`;
  };
  function measure(row) {
    const meters = row.distance_m;
    const distance = !Number.isFinite(meters) ? '' :
      row.sport==='swimming' || meters<1000 ? number(meters)+' 米' : number(meters/1000)+' 公里';
    return (row.sport==='cycling'?[mins(row.duration_min),distance]:[distance,mins(row.duration_min)]).filter(Boolean).join(' · ');
  }
  const list = lines => (lines||[]).map(text=>`<p>${esc(text)}</p>`).join('');
  const button = (act,label,val='',cls='outline',attrs='') =>
    `<button type="button" class="${cls}" data-act="${act}" data-val="${esc(val)}" ${attrs}>${esc(label)}</button>`;
  const field = (name,label,value,type='text',attrs='') =>
    `<label>${esc(label)}<input name="${name}" type="${type}" value="${esc(value)}" ${attrs}></label>`;
  const check = (name,label,checked,value='on') =>
    `<label class="sc-check"><input type="checkbox" name="${name}" value="${esc(value)}"${checked?' checked':''}>${esc(label)}</label>`;
  const select = (name,label,options,value) =>
    `<label>${label}<select name="${name}">${Object.entries(options).map(([v,text])=>
      `<option value="${esc(v)}"${String(value)===v?' selected':''}>${esc(text)}</option>`).join('')}</select></label>`;
  const checks = (name,options,selected) => Object.entries(options).map(([key,label])=>
    check(name,label,selected.map(String).includes(key),key)).join('');
  const formEnd = (text,cancel='取消') => `<div class="sc-actions sc-end">
    ${button('cancel',cancel,'','link')}<button type="submit" class="primary">${text}</button></div>`;
  const allSessions = weeks => weeks.flatMap(w=>w.sessions);
  const onDay = (rows,date) => rows.filter(a=>a.date===date);
  const planned = session => session.kind!=='rest' && session.sport!=='rest' && !session.skipped;
  const weekIndex = (weeks,date) => weeks.findIndex(w=>date>=w.start && date<=daysFrom(w.start,6));

  function eventFields(event,i) {
    const prefix = 'e'+i+'_';
    const minutes = (key,label) => field(prefix+key,label,event[key],'number','min="0.01" step="any" placeholder="选填"');
    return `<section class="sc-event">
      <div class="sc-line"><h3>赛事 ${i+1}</h3>${button('remove-event','移除赛事',i,'link')}</div>
      <div class="sc-grid">
        ${field(prefix+'name','赛事名称',event.name,'text','required maxlength="100"')}
        ${field(prefix+'date','比赛日期',event.date,'date','required')}
        ${select(prefix+'role','赛事优先级',roles,event.role)}
        ${select(prefix+'sport','比赛项目',races,event.sport)}
        ${field(prefix+'distance_km','总距离（公里）',event.distance_km,'number','min="0.001" max="10000" step="any" placeholder="选填"')}
        ${minutes('prior_min','以往成绩（分钟）')}${minutes('target_min','目标总成绩（分钟）')}
      </div>
      <div class="sc-splits" ${event.sport==='triathlon'?'':'hidden'}>
        <p>锁定分项（分钟）<small>　填入即固定，留空交给教练试算。清空即可解除锁定。</small></p>
        <div class="sc-grid">${Object.entries(parts).map(([key,label])=>
          field(prefix+key,label,event.splits?.[key],'number','min="0.01" step="any" placeholder="自动"')).join('')}</div>
      </div>
    </section>`;
  }

  function settingsForm(draft,model) {
    const first = !model.weeks.length;
    const start = first||model.settings.start>=model.today ? model.today : model.settings.start;
    const preferred = {...weekdays,'':'由教练判断'};
    const limits = {'':'由教练判断',0:'不安排',1:'最多 1 次',2:'最多 2 次',3:'最多 3 次'};
    return `<form id="scSettings" class="sc-stack" autocomplete="off">
      <section class="panel sc-stack">
        <div class="sc-line"><h2>目标与周期</h2><small>按档案时区 · 今天 ${esc(model.today)}</small></div>
        <div class="sc-grid">
          ${select('mode','训练目标',modes,draft.mode)}
          ${select('focus','优先提升',disciplines,draft.focus)}
          ${field('start','开始日期',draft.start,'date',`required min="${esc(start)}" max="${daysFrom(model.today,366)}"`)}
          ${field('weeks','周期（周）',draft.weeks,'number','required min="1" max="52"')}
        </div>
        <div class="sc-line"><div><h3>比赛与成绩</h3><small>可以暂不设比赛。多场赛事最多选一场主赛。</small></div>
          ${button('add-event','＋ 添加赛事')}</div>
        ${draft.events.map(eventFields).join('')}
      </section>
      <section class="panel sc-stack">
        <h2>每周怎么练</h2>
        <div class="sc-line"><b>训练项目</b><div class="sc-actions">${checks('sports',disciplines,draft.sports)}</div></div>
        <div class="sc-line"><b>可训练日</b><div class="sc-actions">${checks('days',weekdays,draft.days)}</div></div>
        <div class="sc-grid">
          ${select('quality_day','偏好强度日',preferred,draft.quality_day??'')}
          ${select('long_day','偏好长课日',preferred,draft.long_day??'')}
          ${select('quality_limit','每周强度课',limits,draft.quality_limit??'')}
          ${select('weather','预计天气',weather,draft.weather)}
        </div>
        ${field('blocked_dates','额外休息日（选填）',draft.blocked_dates.join('、'),'text','placeholder="如 2027-01-05，2027-01-07"')}
        ${check('indoor_bike','可以安排室内骑行',draft.indoor_bike)}
        <div>${check('auto_ease','允许教练自动小幅减量',draft.auto_ease)}
          <small>减量记录可撤销。重要调整仍需你逐项确认，手动锁定的课程会保留。</small></div>
      </section>
      ${formEnd('预览全周期计划',first?'恢复默认':'返回课表')}
    </form>`;
  }
  function readSettings(form,events) {
    const value = key => form.get(key)?.trim() || '';
    const numeric = key => value(key)==='' ? null : Number(value(key));
    return {
      start:value('start'), weeks:numeric('weeks'), focus:value('focus'), mode:value('mode'),
      sports:form.getAll('sports'), days:form.getAll('days').map(Number),
      quality_day:numeric('quality_day'), long_day:numeric('long_day'), quality_limit:numeric('quality_limit'),
      weather:value('weather'), auto_ease:form.has('auto_ease'), indoor_bike:form.has('indoor_bike'),
      blocked_dates:value('blocked_dates').split(/[\s,，、]+/).filter(Boolean),
      events:events.map((_,i)=>{
        const prefix='e'+i+'_';
        const get = k=>value(prefix+k), num = k=>numeric(prefix+k);
        const splits={};
        if(get('sport')==='triathlon'){
          for(const key of Object.keys(parts))if(num(key)!=null)splits[key]=num(key);
        }
        return {name:get('name'),date:get('date'),sport:get('sport'),role:get('role'),
          distance_km:num('distance_km'),prior_min:num('prior_min'),target_min:num('target_min'),splits};
      })
    };
  }

  function courseForm(action,draft,model) {
    const edit=action==='edit';
    return `<form class="panel sc-stack" autocomplete="off">
      <div class="sc-grid">
        ${field('date','训练日期',draft.date,'date',`required min="${esc(model.today)}" max="${daysFrom(model.weeks.at(-1).start,6)}"`)}
        ${select('sport','运动项目',edit?sports:races,draft.sport)}
        ${field('title','课名',draft.title,'text','required maxlength="120"')}
        ${field('duration_min','时长（分钟）',draft.duration_min,'number','min="1"')}
        ${field('distance_m','距离（米）',draft.distance_m,'number','min="1"')}
      </div>
      <label>训练内容<textarea name="detail" rows="4" required maxlength="1500">${esc(draft.detail)}</textarea></label>
      ${edit?check('locked','锁定这节课，重新排课时保留',draft.locked):''}
      ${formEnd(edit?'预览改课':'预览新增课程')}
    </form>`;
  }
  function feedbackForm(draft,session,model) {
    const taken = new Set(model.feedback.filter(f=>f.id!==session.id).map(f=>f.activity_id));
    const candidates = model.activities.filter(a=>!taken.has(a.id) && a.sport===session.sport &&
      a.date<=model.today && a.date>=daysFrom(session.date,-1) && a.date<=daysFrom(session.date,1));
    const choices = {'':'暂不关联'};
    candidates.forEach((a,i)=>choices[a.id]=`${a.date} · ${sport(a.sport)} · ${measure(a)}（${i+1}）`);
    if(draft.activity_id&&!Object.hasOwn(choices,draft.activity_id))choices[draft.activity_id]='保留已关联活动';
    return `<form class="panel sc-stack" autocomplete="off">
      <div><h2>${esc(session.date)} · ${esc(session.title)}</h2><p>${esc(session.detail)}</p></div>
      <div class="sc-grid">
        ${select('effort','练下来感觉如何？',efforts,draft.effort)}
        ${session.reps?field('completed',`完成组数（计划 ${session.reps} 组）`,draft.completed,'number','min="0" max="100" placeholder="选填"'):''}
        ${select('reason','调整原因（选填）',reasons,draft.reason)}
      </div>
      ${select('activity_id','关联实际活动（选填）',choices,draft.activity_id)}
      <small>${candidates.length?'只列出当天及前后一天同项目、未被其他课程关联的活动。':'暂无可关联活动，也可以只记录感受。'}</small>
      ${formEnd('预览反馈','跳过，不记录')}
    </form>`;
  }
  function readDraft(form,editor) {
    const num = k => form.get(k) ? Number(form.get(k)) : null;
    switch(editor.action) {
      case 'generate':return readSettings(form,editor.draft.events);
      case 'feedback':return {effort:form.get('effort'),reason:form.get('reason'),completed:num('completed'),
        activity_id:form.get('activity_id')||null};
      default:return {date:form.get('date'),sport:form.get('sport'),title:form.get('title'),
        duration_min:num('duration_min'),distance_m:num('distance_m'),detail:form.get('detail'),
        ...(editor.action==='edit'?{locked:form.has('locked')}:{})};
    }
  }

  function evidence(model) {
    const {analysis={},settings:s}=model;
    const events=s.events.map((e,i)=>{
      const info=analysis.events?.[i]||{};
      const splits={...info.suggested_splits,...info.splits,...e.splits};
      const times=Object.entries(parts).filter(([k])=>Number.isFinite(splits[k]));
      return `<article class="sc-race">
        <div class="sc-line"><h3>${esc(e.name)}</h3><span class="sc-tag">${esc(roles[e.role])}</span></div>
        <p>${esc(e.date)} · ${esc(sport(e.sport))}${e.distance_km?' '+number(e.distance_km)+' 公里':''}</p>
        <p>目标 ${mins(e.target_min)||'待定'}${e.prior_min?'　以往 '+mins(e.prior_min):''}</p>
        ${times.length?`<div class="sc-parts">${times.map(([k,label])=>
          `<span>${label}<b>${number(splits[k])} 分</b><small>${e.splits?.[k]!=null?'已锁定':'试算'}</small></span>`).join('')}</div>`:''}
        ${info.gap_min?`<p class="warning">分项合计比目标${info.gap_min>0?'多':'少'} ${mins(Math.abs(info.gap_min))}</p>`:''}
        <p class="muted">${esc(info.description)}</p>
      </article>`;
    }).join('');
    return `<div class="sc-pair">
      <section class="panel sc-stack"><h2>训练习惯与安排依据</h2>
        <div class="sc-prose">${list(analysis.summary)||'<p>尚无足够记录判断习惯，请先核对每周可训练日。</p>'}</div>
        <div class="sc-preference">
          <p>${s.days.map(i=>esc(weekdays[i])).join('、')||'暂未选择训练日'} · ${s.sports.map(k=>esc(sport(k))).join('、')}</p>
          <p>强度课偏好 ${esc(weekdays[s.quality_day]||'由教练判断')} · 长课偏好 ${esc(weekdays[s.long_day]||'由教练判断')}
            ${s.quality_limit!=null?' · 每周强度课最多 '+number(s.quality_limit)+' 次':''}</p>
          <p>天气${esc(weather[s.weather])} · ${s.indoor_bike?'可室内骑行':'未选室内骑行'} · ${s.auto_ease?'允许自动小幅减量':'减量前先确认'}</p>
          ${s.blocked_dates.length?`<p>额外休息日 ${esc(s.blocked_dates.join('、'))}</p>`:''}
        </div>
        <h3>阶段成果</h3><div class="sc-prose">${list(analysis.progress)||'<p>积累更多训练记录后再评估变化。</p>'}</div>
      </section>
      <section class="panel sc-stack"><h2>赛事与目标</h2>
        ${events||'<p class="muted">还没有赛事。比赛确定后，可以在「目标与偏好」中随时加入。</p>'}
      </section>
    </div>`;
  }
  function adjustments(model,preview) {
    const {changes=[],suggestions=[]}=model;
    if(!changes.length&&!suggestions.length)return '';
    return `<section class="panel sc-stack"><h2>建议与调整记录</h2>
      ${suggestions.map(item=>`<div class="sc-line"><p><b class="warning">待确认　</b>${esc(item.description)}</p>

        ${preview?'':'<div class="sc-actions">'+button('dismiss','不采纳',item.id,'link')+(model.blocked?'':button('accept','预览调整',item.id))+'</div>'}</div>`).join('')}
      ${changes.map(item=>`<div class="sc-line"><p>${item.undone?'<b class="muted">已撤销　</b>':''}${esc(item.description)}</p>
        ${item.undoable&&!preview&&!model.blocked?button('undo','预览撤销',item.id):''}</div>`).join('')}
    </section>`;
  }

  function execution(feedback,reps) {
    if(!feedback)return '';
    const total=feedback.planned??reps;
    return `<p class="accent">${[
      feedback.completed==null?'':`完成 ${number(feedback.completed)}${total?' / '+number(total):''} 组`,
      efforts[feedback.effort],reasons[feedback.reason]
    ].filter(Boolean).map(esc).join(' · ')}</p>`;
  }
  function compare(model,session,date) {
    const original=allSessions(model.initial);
    const first=session&&original.find(row=>row.id===session.id);
    const baseline=first?[first]:onDay(original,date);
    const response=model.feedback.find(row=>row.id===session?.id);
    const actual=model.activities.filter(a=>a.date===date || a.id===response?.activity_id);
    const summary=r=>`<p>${esc(r.title)}${measure(r)?' · '+measure(r):''}
      ${r.date!==date?'（'+esc(r.date)+'）':''}</p>`;
    return `<div class="sc-compare">
      <div><small>初始计划</small>${baseline.map(summary).join('')||'<p>初版未安排</p>'}</div>
      <div><small>当前安排</small>${session?summary(session):'<p>没有课程</p>'}</div>
      <div><small>实际记录</small>${execution(response,session?.reps)}
        ${actual.map(a=>`<p>${esc(sport(a.sport))} · ${measure(a)}
          ${a.id===response?.activity_id?'（已关联 · '+esc(a.date)+'）':'（当天活动）'}</p>`).join('')||'<p>暂无活动记录</p>'}
      </div>
    </div>`;
  }
  function dayDetail(model,date,rows,session,preview) {
    const feedback=model.feedback.find(f=>f.id===session?.id);
    const canChange=!model.blocked && session && !feedback && date>=model.today && !preview;
    const canLog=session && planned(session) && date<=model.today && !preview;
    return `<section class="panel sc-stack sc-detail">
      ${rows.length>1?`<div class="sc-actions">${rows.map((r,i)=>button('session',(i+1)+' · '+r.title,r.id,'outline',
        `aria-pressed="${r===session}"`)).join('')}</div>`:''}
      <div class="sc-line">
        <div><small>${date} · ${dayName(date)}</small>
          <h2>${session?icon(session.sport)+' '+esc(session.title):'当天未排课'}
            ${session?.locked?'<span class="sc-tag">已锁定</span>':''}</h2>
        </div>
        <div class="sc-actions">
          ${canLog?button('feedback',feedback?'修改反馈':'课后反馈（可跳过）','','primary'):''}
          ${canChange?button('edit','手动改课')+button('lock',session.locked?'解锁':'锁定'):''}
          ${canChange&&planned(session)?button('skip','取消这节课','','link'):''}
          ${date>=model.today&&!preview&&!model.blocked?button('add','＋ 添加课程'):''}
        </div>
      </div>
      ${session?`<div class="sc-instructions"><p>${esc(session.detail)}</p>
        ${session.effort?`<p class="accent">预期感受　${esc(session.effort)}</p>`:''}
        ${session.reason?`<p class="muted">这样安排的原因　${esc(session.reason)}</p>`:''}</div>`:''}
      ${compare(model,session,date)}
    </section>`;
  }
  function weekStrip(weeks,index) {
    // A zero-duration or undated workout never adds volume to the chart.
    const totals=weeks.map(w=>w.sessions.reduce((n,r)=>n+(planned(r)&&Number.isFinite(r.duration_min)?r.duration_min:0),0));
    const max=Math.max(1,...totals);
    return `<div class="sc-week-strip" role="group" aria-label="按周查看计划">
      ${weeks.map((w,i)=>{
        const label=`第 ${i+1} 周 · ${w.phase} · ${w.start} · ${mins(totals[i])}`;
        return `<button type="button" data-act="week" data-val="${i}" aria-pressed="${index===i}"
          title="${esc(label)}" aria-label="${esc(label)}">
          <i style="height:${Math.round(totals[i]/max*36)+3}px"></i>${i+1}</button>`;
      }).join('')}
    </div>`;
  }
  function calendar(model,state,preview) {
    const {weeks,today}=model;
    const current=weekIndex(weeks,today);
    let index=weekIndex(weeks,state.date);
    if(index<0){
      index=Math.max(0,current);
      state.date=current<0?weeks[index].start:today;
    }
    const week=weeks[index],end=daysFrom(week.start,6);
    const status=end<today?'历史周':week.status==='forecast_only'?
      (week.start<=today?'本周待复核':'预测周'):'';
    const rows=onDay(week.sessions,state.date);
    const selected=rows.find(r=>r.id===state.id)||rows.find(planned)||rows[0];
    state.id=selected?.id;
    const days=Array.from({length:7},(_,d)=>{
      const date=daysFrom(week.start,d),lessons=onDay(week.sessions,date);
      const sessions=lessons.map(r=>`<span class="sc-lesson">
        ${icon(r.sport)}<b>${esc(r.title)}</b>
        <small>${measure(r)}${r.locked?' <span class="accent">已锁定</span>':''}</small></span>`).join('');
      return `<button type="button" data-act="day" data-val="${date}" aria-pressed="${date===state.date}"
          ${date===today?'aria-current="date"':''}>
        <span class="sc-date">${date===today?'今天':dayName(date)} <b>${md(date)}</b></span>
        ${sessions||'<span class="muted">未安排</span>'}
        ${model.activities.some(a=>a.date===date)?'<small class="accent">有活动记录</small>':''}
      </button>`;
    }).join('');
    return `<section class="panel sc-calendar sc-stack">
        <div class="sc-line"><h2>第 ${index+1} 周 · ${esc(week.phase)}${status?`<span class="sc-tag">${status}</span>`:''}</h2>
          <div class="sc-actions">
            ${button('week','上一周',index-1,'outline',index===0?'disabled':'')}
            ${current>=0?button('today','今天'):''}
            ${button('week','下一周',index+1,'outline',index===weeks.length-1?'disabled':'')}
          </div>
        </div>
        <div><div class="sc-line"><small>${week.start} 至 ${end}</small><small>按计划时长显示 · 选择周次查看</small></div>
          ${weekStrip(weeks,index)}</div>
        <div class="sc-line"><p>${esc(week.reason)}</p>
          ${!preview&&!model.blocked&&end>=today?button('replan','重排这一周','','link'):''}</div>
        <div class="sc-days">${days}</div>
      </section>
      ${dayDetail(model,state.date,rows,selected,preview)}`;
  }

  function previewChanges(saved,model) {
    if(!saved.weeks.length)return '';
    const before=new Map(allSessions(saved.weeks).map(r=>[r.id,r]));
    const changed=[];
    const describe=r=>r?[r.date,r.title,measure(r),r.locked?'已锁定':'',r.detail].filter(Boolean).map(esc).join(' · '):'无';
    const compare=(old,next)=>{
      const from=describe(old),to=describe(next);
      if(from!==to)changed.push(`<li><small>原安排　${from}</small><p>拟改为　${to}</p></li>`);
    };
    for(const row of allSessions(model.weeks)){
      compare(before.get(row.id),row);
      before.delete(row.id);
    }
    for(const old of before.values())compare(old,null);
    return changed.length?`<details class="sc-diff" ${changed.length<4?'open':''}>
      <summary>核对 ${changed.length} 项课程变化</summary><ol>${changed.join('')}</ol></details>`:'';
  }

  function guidance(model) {
    const notes=model.warnings||[];
    if(!notes.length)return '';
    if(model.blocked)return `<div class="sc-warnings">${list(notes)}</div>`;
    return `<div class="sc-guidance">
      <p>${esc(notes[0])}</p>
      ${notes.length>1?`<details><summary>查看其余 ${notes.length-1} 条依据与提示</summary>
        ${list(notes.slice(1))}</details>`:''}
    </div>`;
  }

  function previewSummary(body,model,saved) {
    if(body.action==='feedback'){
      const session=allSessions(saved.weeks).find(r=>r.id===body.id);
      const activity=model.activities.find(a=>a.id===body.activity_id);
      return `<div><b>${esc(session.date)} · ${esc(session.title)}</b>
        ${execution(body,session.reps)}
        <p>${activity?'关联活动　'+esc(activity.date)+' · '+esc(sport(activity.sport))+' · '+measure(activity):'未关联活动'}</p></div>`;
    }
    if(body.action==='generate'){
      const s=model.settings;
      return `<div><p>${esc(s.start)} 开始 · 每周可练 ${s.days.length} 天 · ${s.events.length} 场赛事 ·
        ${s.auto_ease?'允许自动小幅减量':'减量前先确认'}</p>
        ${s.events.map(e=>`<p>${esc(e.date)} · ${esc(e.name)} · ${esc(roles[e.role])}${e.target_min?' · 目标 '+mins(e.target_min):''}</p>`).join('')}</div>`;
    }
    if(body.action==='dismiss'){
      return `<p>${esc(saved.suggestions.find(s=>s.id===body.id)?.description)}</p>`;
    }
    return '';
  }

  function dashboard(model,state,pending,saved) {
    const {settings:s,weeks,version}=model;
    const action=pending?.body.action;
    const blocked=model.blocked&&!['feedback','dismiss'].includes(action);
    const title=pending?'预览 · '+actions[action]:'耐力教练';
    return `<div class="sc-line">
      <div><h1 tabindex="-1">${title}</h1>
        <p class="muted sc-title-note">${weeks.length?`<span>${esc(modes[s.mode])} · ${esc(sport(s.focus))}优先</span>
          <span>${weeks.length} 周 / ${weeks.length*7} 天</span>
          ${version?'<span>'+(pending?'拟保存为':'已保存')+'第 '+number(version)+' 版</span>':''}`:'尚未建立训练周期'}</p>
      </div>
      ${pending||model.blocked?'':`<div class="sc-actions">${button('settings','目标与偏好')}${button('review','复盘并预览调整','','primary')}</div>`}
    </div>
    ${pending?`<div class="sc-stack notice"><h3>仅预览，尚未保存</h3>
      <small>确认后保存在本机周期日历，七天正式课表和设备安排保持不变。</small>
      ${previewSummary(pending.body,model,saved)}
      <p>${esc(model.message)}</p>
      ${blocked?'<p class="warning">当前暂不能保存这项调整，请查看下方提示。</p>':''}
      ${previewChanges(saved,model)}
    </div>`:''}
    ${guidance(model)}
    ${weeks.length?calendar(model,state,!!pending):''}
    ${adjustments(model,pending)}${evidence(model)}
    ${pending?`<div class="sc-actions sc-end sc-confirm">
      ${button('cancel-preview','返回修改')}${!blocked&&model.preview_hash?button('confirm','确认保存','','primary'):''}
    </div>`:''}`;
  }
  function startEditor(action,model,state,session) {
    let draft;
    if(action==='generate')draft=structuredClone(model.settings);
    else if(action==='add')draft={date:state.date,sport:model.settings.focus};
    else if(action==='edit')draft={...session,locked:true};
    else draft={...model.feedback.find(f=>f.id===session.id)};
    state.editor={action,draft,id:session?.id,revision:model.revision,version:model.version};
  }
  function editorPage(editor,model) {
    const {action,draft,id}=editor;
    const first=!model.weeks.length;
    const title=first?'耐力教练':action==='generate'?'目标与偏好':actions[action];
    const session=allSessions(model.weeks).find(r=>r.id===id);
    return `<div class="sc-line">
      <div><h1 tabindex="-1">${title}</h1>
        <p class="muted">${first?'先核对你的习惯和目标，再预览每天的安排。':'先看调整结果，确认后才会保存。'}</p></div>
      ${first?'':button('cancel','返回课表','','link')}
    </div>
    ${first?`<div class="notice"><h3>近期训练习惯</h3>${list(model.analysis?.summary)||'<p>暂时没有足够记录。请核对下方偏好，之后可以随时修改。</p>'}</div>
      ${guidance(model)}`:''}
    ${action==='generate'?settingsForm(draft,model):action==='feedback'?
      feedbackForm(draft,session,model):courseForm(action,draft,model)}`;
  }

  // Only the confirmed projection, the editable draft and a single immutable request
  // snapshot are kept. The host keeps navigation state in memory, outside the URL.
  window.renderSeason = async function renderSeason({api,state,isCurrent}) {
    const main=document.getElementById('main');
    main.innerHTML='<div id="tmSeason" class="sc-stack"><p class="panel empty">正在读取训练周期…</p></div>';
    const root=main.querySelector('#tmSeason');
    let saved,pending,busy=false,problem='',notice='',needsRead=false;
    const session=()=>allSessions(saved.weeks).find(r=>r.id===state.id);
    function draw(focus='h1') {
      if(!isCurrent())return;
      const content=!saved?'':state.editor&&!pending?editorPage(state.editor,saved):
        dashboard(pending?.model||saved,state,pending,saved);
      root.innerHTML=`${problem?`<div class="sc-line sc-warnings" role="alert" tabindex="-1">
        <p>${esc(problem)}</p>${button('reload','重新读取')}</div>`:''}
        ${notice?`<p class="notice" role="status">${esc(notice)}</p>`:''}${content}`;
      const strip=root.querySelector('.sc-week-strip');
      if(strip){
        const active=strip.querySelector('[aria-pressed=true]');
        strip.scrollLeft=active.offsetLeft+(active.offsetWidth-strip.clientWidth)/2;
      }
      const target=problem?'[role="alert"]':focus;
      if(!target)return;
      const item=root.querySelector(target);
      if(!item)return;
      item.focus({preventScroll:true});
      if(target==='h1'||problem)window.scrollTo(0,0);
      else item.scrollIntoView({block:'nearest',inline:'nearest'});
    }
    function busyState(on) {
      busy=on;
      root.setAttribute('aria-busy',String(on));
      if(on)root.setAttribute('inert','');
      else root.removeAttribute('inert');
    }
    function adopt(model) {
      saved=model;
      needsRead=false;
      if(state.editor&&state.editor.revision!==model.revision){
        // A new observation invalidates the old preview. Never replay an edit
        // on a different saved plan, or once the application blocks scheduling.
        if(state.editor.version===model.version&&(!model.blocked||state.editor.action==='feedback')){
          state.editor.revision=model.revision;
          notice='训练记录已更新，保留了未提交的内容。请核对后重新预览。';
        }else{
          state.editor=null;
          notice='计划或身体状态已变化，已切换到当前版本，请重新核对。';
        }
      }
      if(!model.weeks.length&&!state.editor&&!model.blocked)startEditor('generate',saved,state);
    }
    async function load(initial=false) {
      busyState(true);
      try{
        const model=await api('season');
        if(!isCurrent())return;
        adopt(model);
      }catch(e){
        problem=e.message;
        needsRead=true;
      }finally{
        busyState(false);
        draw(initial?null:'h1');
      }
    }
    async function preview(request) {
      if(needsRead){problem='请先重新读取最新计划，再预览调整。';draw();return}
      const body={...request,revision:saved.revision};
      busyState(true);
      try{
        const model=await api('season',body);
        if(!isCurrent())return;
        pending={body,model,previous:{date:state.date,id:state.id}};
        if(body.patch?.date)state.date=body.patch.date;
        if(body.action==='add'){
          const known=new Set(allSessions(saved.weeks).map(r=>r.id));
          state.id=allSessions(model.weeks).find(r=>r.date===state.date&&!known.has(r.id))?.id;
        }
      }catch(e){problem=e.message}
      finally{busyState(false);draw()}
    }
    async function confirmPreview() {
      if(!pending?.model.preview_hash)return;
      const {model,body}=pending;
      busyState(true);
      try{
        const result=await api('season',{...body,confirm_hash:model.preview_hash});
        if(!isCurrent())return;
        state.editor=null;
        adopt(result);
        notice=result.message||'已保存。';
      }catch(e){
        if(!isCurrent())return;
        problem=e.message+' 未重复提交。';
        try{
          const latest=await api('season');
          if(!isCurrent())return;
          adopt(latest);
          problem+=' 已重新读取，请核对当前版本。';
        }catch{
          needsRead=true;
          problem+=' 暂时无法核实保存结果，请重新读取。';
        }
      }finally{
        pending=null;
        busyState(false);
        draw();
      }
    }

    root.oninput=e=>{
      const editor=state.editor;
      if(!editor||busy||pending||!e.target.form)return;
      editor.draft=readDraft(new FormData(e.target.form),editor);
      if(editor.action==='generate'&&e.target.name.endsWith('_sport')){
        const fields=e.target.closest('.sc-event').querySelector('.sc-splits');
        fields.hidden=e.target.value!=='triathlon';
      }
    };
    root.onsubmit=e=>{
      e.preventDefault();
      if(busy||pending||!state.editor||!isCurrent())return;
      problem=notice='';
      const editor=state.editor;
      const {action,id}=editor;
      const draft=readDraft(new FormData(e.target),editor);
      editor.draft=draft;
      if(action==='generate'){
        if(!draft.sports.includes(draft.focus))problem='请把优先提升的项目也勾选为训练项目。';
        else if(!draft.days.length)problem='请至少选一个可训练日。';
        if(problem){draw();return}
        return preview({action,settings:draft});
      }
      if(action==='feedback')return preview({action,id,...draft});
      return preview({action,...(id?{id}:{}),patch:draft});
    };
    root.onclick=e=>{
      const control=e.target.closest('button[data-act]');
      if(!control||busy||!isCurrent())return;
      const {act,val}=control.dataset;
      problem=notice='';
      const model=pending?.model||saved;
      switch(act){
        case 'reload':return load();
        case 'week':{
          const week=model.weeks[Number(val)];
          if(!week)return;
          state.date=week.start;
          state.id=null;
          return draw('.sc-week-strip [aria-pressed=true]');
        }
        case 'today': case 'day':
          state.date=act==='today'?model.today:val;
          state.id=null;
          return draw('.sc-days [aria-pressed=true]');
        case 'session':
          state.id=val;
          return draw('[data-act=session][aria-pressed=true]');
        case 'cancel-preview':
          Object.assign(state,pending.previous);
          pending=null;
          return draw();
        case 'confirm':return confirmPreview();
      }
      if(pending)return;
      switch(act){
        case 'settings':startEditor('generate',saved,state);break;
        case 'edit': case 'feedback': case 'add':startEditor(act,saved,state,act==='add'?null:session());break;
        case 'cancel':
          state.editor=null;
          if(!saved.weeks.length)startEditor('generate',saved,state);
          return draw(saved.weeks.length?'.sc-days [aria-pressed=true]':'h1');
        case 'add-event':{
          const events=state.editor.draft.events;
          events.push({name:'',date:'',sport:'triathlon',role:events.length?'undecided':'primary',splits:{}});
          return draw(`[name="e${events.length-1}_name"]`);
        }
        case 'remove-event':
          state.editor.draft.events.splice(Number(val),1);
          return draw('[data-act=add-event]');
        case 'lock':return preview({action:'edit',id:state.id,patch:{locked:!session().locked}});
        case 'skip':return preview({action:'edit',id:state.id,patch:{skip:true,locked:true}});
        case 'replan':return preview({action:act,week:weekIndex(model.weeks,state.date)+1});
        case 'review':return preview({action:act});
        case 'accept':case 'dismiss':case 'undo':return preview({action:act,id:val});
        default:return;
      }
      draw();
    };
    return load(true);
  };
})();
