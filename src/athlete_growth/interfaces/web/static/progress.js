(() => {
  'use strict';
  const metrics = {
    sleep_min:['睡眠时长', 'moon', '#c1a6fd', '按睡眠记录的归属日统计，缺少分项时取当日摘要。'],
    resting_hr:['静息心率', 'heart', '#ff9590', '取当日摘要中的静息心率，缺失的日期留空。'],
    hrv_ms:['夜间 HRV', 'wave', '#78b4fe', '只比较同一来源的夜间均值，缺失日期留空。'],
    load_7d:['7 天训练负荷', 'load', '#77edc2', '每个点合计当天及之前 6 天的可比负荷，缺少活动、负荷或计算口径不同时留空。']
  };
  const types = {aerobic:'有氧', quality:'质量课', long:'长距离', recovery:'恢复', brick:'转换'};
  const sports = {running:'跑步', cycling:'骑行', swimming:'游泳', triathlon:'铁三', other:'其他'};
  const status = {completed:'已完成', partial:'部分完成', substituted:'已替换', skipped:'已跳过'};
  const finite = Number.isFinite;
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
    '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
  }[c]));
  const md = day => day.slice(5).replace('-', '/');
  const format = (key,n) => {
    if (!finite(n)) return '—';
    if (key === 'sleep_min') return Math.floor(n/60)+' 时 '+n%60+' 分';
    return n.toLocaleString('zh-CN',{maximumFractionDigits:1}) +
      ({resting_hr:' bpm', hrv_ms:' ms', load_7d:''}[key] || '');
  };

  function goal(g) {
    const type = {sport:'运动',race:'赛事',body:'身体'}[g.goal_type] || '训练';
    const when = !finite(g.days_left) ? '未设截止日' : g.days_left < 0 ?
      '已过目标日期' : g.days_left ? '还剩 '+g.days_left+' 天' : '今天到期';
    const target = g.target_metric && finite(g.target_value) ?
      `<p>${esc(g.target_metric)} · ${g.target_value}</p>` : '';
    return `<article class="pg-goal">
      <div class="row"><small>${type}目标${g.priority?' · 优先级 '+g.priority:''}</small>
      <span class="${g.days_left<0?'warning':'accent'} small">${when}</span></div>
      <h3>${esc(g.title)}</h3>${target}
      ${g.deadline?`<small>截止 ${esc(g.deadline)}</small>`:''}
    </article>`;
  }

  function session(s, today) {
    const detail = [
      types[s.session_type], {easy:'轻松',quality:'质量'}[s.intensity],
      finite(s.duration_min) ? s.duration_min+' 分钟' : '',
      finite(s.distance_m) ? s.distance_m+' 米' : ''
    ].filter(Boolean).join(' · ');
    const feedback = [
      finite(s.rpe) ? 'RPE '+s.rpe+'/10' : '',
      finite(s.pain_after) ? '训练后疼痛 '+s.pain_after+'/10' : ''
    ].filter(Boolean).join(' · ');
    const state = status[s.status] || (s.date<=today?'待核对':'已安排');
    return `<article class="pg-session">
      <span class="${s.date===today?'accent':'muted'}">${s.date===today?'今天':esc(md(s.date))}</span>
      <div><b>${sports[s.sport]}</b> ${detail}
      <p class="muted small">${esc(s.goal_title)||'关联目标已变更或缺失，课表待复核'}</p>
      ${feedback?`<p class="small">${feedback}</p>`:''}</div>
      <span class="small ${s.status==='completed'?'accent':!s.status&&s.date<=today?'warning':'muted'}">${state}</span>
    </article>`;
  }

  function chart(root, rows, key) {
    const values = rows.map(d=>d[key]), valid = values.filter(finite);
    const last = rows.length - 1;
    const host = root.querySelector('.pg-plot');
    if (!valid.length) {
      host.innerHTML = '<p class="empty">这段时间没有可用记录，试试其他指标或时间范围。</p>';
      return;
    }
    const bottom = Math.min(...valid), top = Math.max(...valid);
    const pad = Math.max((top-bottom)*0.1, key==='sleep_min'?10:1);
    const lo = Math.max(0,Math.floor(bottom-pad)), hi = Math.ceil(top+pad);
    const x = i => i/last*100;
    const y = n => (hi-n)/(hi-lo)*100;
    // Start another path after each gap. Individual points remain visible.
    const path = values.map((n,i)=>!finite(n)?'':
      (finite(values[i-1])?'L':'M')+x(i)+','+y(n)).join(' ');
    const ticks = [hi,Math.round((hi+lo)/2),lo].map(n=>
      `<div class="pg-tick" style="top:${y(n)}%"><span>${key==='sleep_min'?(n/60).toFixed(1)+' h':n}</span></div>`
    ).join('');
    host.innerHTML = `<div class="pg-graph" style="--pg:${metrics[key][2]}">
      ${ticks}<svg aria-hidden="true" viewBox="0 0 100 100" preserveAspectRatio="none">
        <path d="${path}" stroke="currentColor" vector-effect="non-scaling-stroke"/></svg>
      ${values.map((n,i)=>finite(n)?`<i style="left:${x(i)}%;top:${y(n)}%"></i>`:'').join('')}
      <div class="pg-guide"></div>
      <input type="range" min="0" max="${last}" value="${last}" step="1" aria-label="选择查看日期">
      <div class="pg-labels">${[0,.25,.5,.75,1].map(f=>
        `<span>${esc(md(rows[Math.round(last*f)].date))}</span>`).join('')}</div>
    </div>`;
    const input = host.querySelector('input');
    const guide = host.querySelector('.pg-guide');
    function show(i) {
      input.value = String(i);
      guide.style.left = x(i)+'%';
      root.querySelector('.pg-date').textContent = rows[i].date;
      root.querySelectorAll('[data-pg-key]').forEach(button=>{
        const k = button.dataset.pgKey;
        button.querySelector('strong').textContent = format(k,rows[i][k]);
      });
      input.setAttribute('aria-valuetext',rows[i].date+' '+format(key,values[i]));
    }
    input.oninput = () => show(input.valueAsNumber);
    input.onpointermove = e => {
      if(e.pointerType==='mouse' && !e.buttons) {
        const rect=input.getBoundingClientRect();
        show(Math.max(0,Math.min(last,Math.round(last*(e.clientX-rect.left)/rect.width))));
      }
    };
    show(last);
  }

  window.renderProgress = (report, openTool) => {
    const root = document.getElementById('main');
    const {days,goals,sessions,date,hrv}=report;
    const shortcut = (id,label) => typeof openTool==='function' ?
      `<button class="link" data-pg-tool="${id}">${label} <svg aria-hidden="true"><use href="#chevron"/></svg></button>` : '';
    let span = 28;
    let key = ['hrv_ms','sleep_min','resting_hr','load_7d'].find(k=>
      days.slice(-span).some(d=>finite(d[k]))) || 'hrv_ms';
    root.innerHTML = `<div class="head row pg-head"><h1>恢复与计划</h1>
      <div class="switch" aria-label="趋势日期范围">${[7,28,90].map(n=>
        `<button data-pg-span="${n}" aria-pressed="${n===span}">${n} 天</button>`).join('')}</div></div>
      <section class="panel pg-recovery">
        <div class="row"><h2>恢复趋势</h2><span class="pg-date"></span></div>
        <div class="pg-metrics">${Object.entries(metrics).map(([k,[label,icon,color]])=>
          `<button data-pg-key="${k}" style="--color:${color}">
            <span class="label"><svg aria-hidden="true"><use href="#${icon}"/></svg>${label}</span>
            <strong></strong><small></small></button>`).join('')}</div>
        <div class="pg-plot"></div>
        <div class="row pg-foot"><div class="pg-caption muted small"></div>
          ${shortcut('preview_check_in','记录今日体感')}</div>
      </section>
      <div class="pair pg-below">
        <section class="panel"><div class="row"><h2>近期课表</h2>
          <div class="switch" aria-label="筛选课表"><button data-pg-filter="all">全部</button>
          <button data-pg-filter="upcoming">今天起</button><button data-pg-filter="past">已核对</button></div>
        </div><p class="note">前后各 13 天 · 每个目标只显示最新批准版本，完成状态以本人确认为准。</p>
        <div class="pg-sessions"></div>
        <div class="pg-shortcuts">
          ${goals.length?shortcut('preview_plan','预览新课表'):''}
          ${sessions.length?shortcut('preview_plan_execution','核对课次'):''}
        </div></section>
        <section class="panel"><div class="row"><h2>当前目标</h2><small>${goals.length} 项有效</small></div>
          ${goals.map(goal).join('')||'<p class="empty">暂无已确认的目标</p>'}
          <div class="pg-shortcuts">
            ${shortcut('propose_goal','新建目标')}
            ${goals.length?shortcut('preview_goal_change','调整目标'):''}
          </div>
        </section>
      </div>`;
    function update() {
      const rows = days.slice(-span);
      root.querySelectorAll('[data-pg-span]').forEach(b=>
        b.setAttribute('aria-pressed',Number(b.dataset.pgSpan)===span));
      root.querySelector('.pg-date').textContent=date;
      root.querySelectorAll('[data-pg-key]').forEach(b=>{
        const k=b.dataset.pgKey;
        b.setAttribute('aria-pressed',k===key);
        b.querySelector('strong').textContent=format(k,rows.at(-1)[k]);
        b.querySelector('small').textContent=rows.filter(d=>finite(d[k])).length+' / '+span+' 天有记录';
      });
      let note = metrics[key][3];
      if(key==='hrv_ms') {
        note += ` 截至今天，近 7 天均值 ${format(key,hrv.recent_7d_mean_ms)}（${hrv.recent_7d_nights} 晚），此前 21 天 ${format(key,hrv.prior_21d_mean_ms)}（${hrv.prior_21d_nights} 晚）。`;
        if(!finite(hrv.recent_7d_mean_ms)||!finite(hrv.prior_21d_mean_ms)) note+=' 两段分别需至少 3 晚、7 晚记录。';
      }
      if(key==='load_7d') note+=({session_rpe:' 采用时长 × RPE。',device:' 采用同来源的设备负荷。',unknown:' 设备来源不详。'}[report.load_method]||'');
      root.querySelector('.pg-caption').textContent=note;
      chart(root,rows,key);
    }
    function filter(by) {
      root.querySelectorAll('[data-pg-filter]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.pgFilter===by));
      root.querySelector('.pg-sessions').innerHTML=sessions.filter(s=>
        by==='all'||(by==='upcoming'?s.date>=date:!!s.status)).map(s=>session(s,date)).join('')||
        '<p class="empty">这段时间没有符合条件的课表</p>';
    }
    root.querySelectorAll('[data-pg-key]').forEach(b=>b.onclick=()=>{key=b.dataset.pgKey;update()});
    root.querySelectorAll('[data-pg-span]').forEach(b=>b.onclick=()=>{span=Number(b.dataset.pgSpan);update()});
    root.querySelectorAll('[data-pg-filter]').forEach(b=>b.onclick=()=>filter(b.dataset.pgFilter));
    root.querySelectorAll('[data-pg-tool]').forEach(b=>b.onclick=()=>openTool(b.dataset.pgTool));
    update();filter('all');
  };
})();
