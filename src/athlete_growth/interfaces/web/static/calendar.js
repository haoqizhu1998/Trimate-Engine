/* Read-only calendar over the local, profile-dated dashboard projection. */
(() => {
  'use strict';
  const sports = {
    running: ['跑步', '#78edc1', 'running'],
    cycling: ['骑行', '#79b4ff', 'cycling'],
    swimming: ['游泳', '#c2a5fd', 'swimming'],
    triathlon: ['铁三', '#ffbb72', 'wave'],
    other: ['其他', '#a0b3bd', 'load']
  };
  const periods = {week: '周', month: '月', quarter: '季', year: '年'};
  const weekdays = [...'一二三四五六日'].map(d => '周' + d);
  const symbol = id => `<svg aria-hidden="true"><use href="#${id}"/></svg>`;
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({
    '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
  }[c]));
  const number = (value, decimals = 0) => value.toLocaleString('zh-CN', {
    maximumFractionDigits: decimals, minimumFractionDigits: decimals
  });
  const valid = n => Number.isFinite(n) && n >= 0;
  const dayMs = 86400000;
  // Treat athlete-local ISO dates as day numbers. Never convert them to browser time.
  const day = iso => Date.parse(iso + 'T00:00:00Z') / dayMs;
  const date = d => new Date(d * dayMs);
  const label = d => date(d).toISOString().slice(0, 10);
  const weekday = d => (date(d).getUTCDay() + 6) % 7;
  const first = (year, month) => Date.UTC(year, month, 1) / dayMs;
  const range = (a, b) => label(a).replaceAll('-', '.') + ' – ' + label(b).replaceAll('-', '.');
  let selected, lastToday, filter = 'all', subtype = '', period = 'month';

  function windowFor(d, start, today) {
    const y = date(d).getUTCFullYear(), m = date(d).getUTCMonth();
    const monday = d - weekday(d), q = m - m % 3;
    const [from, to] = {
      week: [monday, monday + 6],
      month: [first(y, m), first(y, m + 1) - 1],
      quarter: [first(y, q), first(y, q + 3) - 1],
      year: [first(y, 0), first(y + 1, 0) - 1]
    }[period];
    const a = Math.max(start, from), b = Math.min(to, today);
    return {a, b, previous: a - (b - a + 1), truncated: a > from, ongoing: b < to};
  }

  function hours(mins) {
    if (!valid(mins)) return '—';
    const m = Math.round(mins);
    if (!m && mins > 0) return '&lt;1 分';
    return (m >= 60 ? Math.floor(m / 60) + ' 时 ' : '') + m % 60 + ' 分';
  }
  function distance(meters) {
    if (!valid(meters)) return '—';
    return meters < 1000 ? number(meters) + ' m' : number(meters / 1000, 2) + ' km';
  }
  function summarize(rows) {
    const sum = key => rows.length && rows.every(row => valid(row[key]))
      ? rows.reduce((n, row) => n + row[key], 0) : null;
    return {
      sessions: rows.length, days: new Set(rows.map(row => row.date)).size,
      mins: sum('duration_min'), meters: sum('distance_m')
    };
  }
  function change(current, previous, key) {
    if (!valid(current) || !valid(previous)) return '—';
    if (current === previous) return '持平';
    if (key === 'sessions' || key === 'days') {
      const unit = key === 'sessions' ? ' 次' : ' 天';
      return (current > previous ? '+' : '−') + (Math.abs(current - previous)) + unit;
    }
    if (!previous) return '基数为零';
    const pct = Math.abs(current / previous - 1) * 100;
    return (current > previous ? '+' : '−') + (pct < .05 ? '&lt;0.1' : number(pct, 1)) + '%';
  }

  function review(rows, frame, start) {
    const {a, b, previous, truncated, ongoing} = frame;
    const current = rows.filter(r => r.day >= a && r.day <= b);
    const prior = previous < start ? [] : rows.filter(r => r.day >= previous && r.day < a);
    const now = summarize(current), before = summarize(prior);
    const compare = previous >= start && now.sessions && before.sessions;
    const metrics = [
      ['sessions', '活动次数', now.sessions + ' 次'], ['days', '训练天数', now.days + ' 天'],
      ['mins', '总时长', hours(now.mins)], ['meters', '总距离', distance(now.meters)]
    ];
    let comparison = '与此前 ' + (b - a + 1) + ' 天比较 · ' + range(previous, a - 1);
    if (previous < start) comparison = '此前等长时段超出可查范围，无法对比。';
    else if (!compare) comparison = '至少一个时段没有活动记录，无法对比。';
    const gaps = [];
    for (const [field, name] of [['duration_min', '时长'], ['distance_m', '距离']]) {
      const missing = current.filter(r => !valid(r[field])).length;
      if (missing) gaps.push(`${missing} 次缺${name}`);
    }
    if (compare && (before.mins === null || before.meters === null)) {
      gaps.push('对比期有缺失指标');
    }
    const groups = Object.keys(sports).map(sport => ({
      sport, ...summarize(current.filter(r => r.sport === sport))
    })).filter(g => g.sessions).sort((x, y) => y.sessions - x.sessions);
    return `<section class="panel cal-review">
      <div class="row"><h2>训练复盘</h2><div class="switch" role="group" aria-label="复盘周期">
        ${Object.entries(periods).map(([id, name]) =>
          `<button data-period="${id}" aria-pressed="${id === period}">${name}</button>`).join('')}
      </div></div>
      <p class="cal-range">${range(a, b)}${ongoing ? ' · 截至今天' : ''}</p>
      ${truncated ? '<p class="warning small">本期前段超出可查范围，仅统计可查日期。</p>' : ''}
      <div class="cal-stats">${metrics.map(([key, name, value]) =>
        `<div><small>${name}</small><b>${value}</b>${compare
          ? `<span>${change(now[key], before[key], key)}</span>` : ''}</div>`).join('')}</div>
      <p class="muted small">${comparison}</p>
      ${gaps.length ? `<p class="warning small">${gaps.join('，')}，缺失项不合计或比较。</p>` : ''}
      ${groups.length ? `<div class="cal-breakdown">
        <div class="cal-share" aria-hidden="true">${groups.map(g =>
          `<i style="background:${sports[g.sport][1]};flex:${g.sessions}"></i>`).join('')}</div>
        ${groups.map(g => `<div class="cal-group">
          <span class="marker" style="--color:${sports[g.sport][1]}">${sports[g.sport][0]}</span>
          <span>${g.sessions} 次</span><span>${hours(g.mins)}</span><span>${distance(g.meters)}</span>
        </div>`).join('')}
      </div>` : ''}
    </section>`;
  }

  function monthGrid(index, frame, start, today) {
    const y = date(selected).getUTCFullYear(), m = date(selected).getUTCMonth();
    const a = first(y, m), b = first(y, m + 1) - 1;
    const count = Math.ceil((weekday(a) + b - a + 1) / 7) * 7;
    const month = Array.from({length: count}, (_, i) => {
      const d = a - weekday(a) + i;
      const rows = index.get(d) || [];
      return {d, rows, ...summarize(rows)};
    });
    const max = Math.max(1, ...month.filter(c => c.d >= a && c.d <= b).map(c => c.mins || 0));
    const days = month.map(({d, sessions, rows, mins}) => {
      if (d < a || d > b) return '<span aria-hidden="true"></span>';
      const n = d - a + 1;
      if (d < start || d > today) return `<span class="cal-unavailable">${n}</span>`;
      const kinds = [...new Set(rows.map(row => row.sport))];
      const labels = [...new Set(rows.map(r => esc(r.sport_label || sports[r.sport][0])))];
      const summary = sessions ? `${sessions} 次 · ${labels.join('、')} · ${valid(mins) ? hours(mins) : '缺时长'}` : '无记录';
      const title = `${label(d)} ${weekdays[weekday(d)]} · ${summary}`;
      const total = valid(mins) ? Math.round(mins) : 0;
      const compact = mins === null ? '—' : mins > 0 && total === 0
        ? '&lt;1′' : Math.floor(total / 60) + ':' + String(total % 60).padStart(2, '0');
      const bar = mins > 0 ? `<span class="cal-track">${kinds.map(k => {
        const duration = rows.filter(row => row.sport === k).reduce((t, r) => t + r.duration_min, 0);
        return `<i style="background:${sports[k][1]};width:${duration / max * 100}%"></i>`;
      }).join('')}</span>` : '';
      return `<button data-day="${d}" aria-label="${title}" title="${title}" aria-pressed="${d === selected}"
        class="cal-day${sessions ? ' has-session' : ''}${d >= frame.a && d <= frame.b ? ' in-period' : ''}"
        ${d === today ? 'aria-current="date"' : ''}>
        <span>${n}${sessions > 1 ? `<b>×${sessions}</b>` : ''}</span>
        ${sessions ? `<small>${compact}</small>${bar}` : ''}
      </button>`;
    }).join('');
    return `<section class="panel cal-month">
      <div class="row"><input type="month" class="cal-month-pick" aria-label="选择年月"
        min="${label(start).slice(0,7)}" max="${label(today).slice(0,7)}" value="${label(selected).slice(0,7)}">
        <div class="cal-jump">
        <button class="outline" data-jump="today">今天</button>
        <button class="icon-btn" data-jump="prev" aria-label="上个月" ${a <= start ? 'disabled' : ''}>${symbol('chevron')}</button>
        <button class="icon-btn" data-jump="next" aria-label="下个月" ${b >= today ? 'disabled' : ''}>${symbol('chevron')}</button>
      </div></div>
      <div class="cal-grid">${weekdays.map(s => `<small>${s}</small>`).join('')}${days}</div>
      <p class="muted small">时长以小时和分钟显示，色条按本月最长单日缩放。× 表示同日多次。</p>
    </section>`;
  }

  function selectedDay(rows, latest) {
    const d = date(selected);
    const list = rows.map(row => {
      const [name, color, icon] = sports[row.sport];
      const time = /^\d{2}:\d{2}$/.test(row.time) ? row.time : '—';
      return `<button class="cal-session" data-session="${row.index}">
        <span class="identity"><span class="sport" style="--color:${color}">${symbol(icon)}</span>
          <span>${esc(row.sport_label || name)}<small>${time}</small>
            ${row.name ? `<small title="${esc(row.name)}">${esc(row.name)}</small>` : ''}</span></span>
        <span>${distance(row.distance_m)}<small>${hours(row.duration_min)}</small></span>
        ${symbol('chevron')}
      </button>`;
    }).join('');
    return `<section class="panel cal-detail"><div class="row">
      <h2>${d.getUTCMonth() + 1} 月 ${d.getUTCDate()} 日 · ${weekdays[weekday(selected)]}</h2>
      ${rows.length ? `<small>${rows.length} 次活动</small>` : latest
        ? `<button class="link" data-day="${latest.day}">最近一次 ${symbol('chevron')}</button>` : ''}
      </div>
      ${list || '<p class="note">当天没有符合条件的活动记录。</p>'}
    </section>`;
  }

  window.renderCalendar = (data, openSession, links={}) => {
    const today = day(data.date), requested = day(links.day);
    const linked = Number.isFinite(requested) && label(requested) === links.day;
    // A date linked from wellness or the week strip can predate the first workout.
    const start = Math.min(day(data.start_date), linked ? requested : today);
    if (selected === lastToday || selected < start || selected > today) selected = today;
    lastToday = today;
    if(linked){
      selected=Math.min(requested,today);filter='all';subtype='';
    }
    const activities = data.activities.map((r, index) => ({
      ...r, index, day: day(r.date), sport: Object.hasOwn(sports, r.sport) ? r.sport : 'other'
    })).filter(r => r.day >= start && r.day <= today);
    const main = document.getElementById('main');
    const types = new Map(activities.filter(a => a.sport_type).map(a => [a.sport_type, a.sport_label]));
    if (!types.has(subtype)) subtype = '';
    function render(focus) {
      const rows = activities.filter(row => (filter === 'all' || row.sport === filter)
        && (!subtype || row.sport_type === subtype));
      const frame = windowFor(selected, start, today);
      const index = new Map();
      for (const row of rows) {
        if (!index.has(row.day)) index.set(row.day, []);
        index.get(row.day).push(row);
      }
      const filters = [['all', ['全部项目']], ...Object.entries(sports)
        .filter(([id]) => filter === id || activities.some(r => r.sport === id))];
      main.innerHTML = `<div class="cal-page">
        <div class="row head"><div class="title"><h1>训练日历</h1>
          <span>${today - start + 1} 天 · <span class="cal-timezone"></span></span>
        </div><div class="cal-filters" role="group" aria-label="运动项目">
          ${filters.map(([id, [name, color]]) =>
            `<button data-filter="${id}" aria-pressed="${filter === id}">
              <span ${color ? `class="marker" style="--color:${color}"` : ''}>${name}</span>
            </button>`).join('')}
          ${types.size ? `<select aria-label="细分项目" class="cal-type">
            <option value="">细分项目</option>
            ${[...types].map(([key,name]) => `<option value="${esc(key)}" ${key === subtype ? 'selected' : ''}>${esc(name)}</option>`).join('')}
          </select>` : ''}
        </div></div>
        <div class="cal-layout">
          ${monthGrid(index, frame, start, today)}
          <div class="cal-aside">
            ${selectedDay([...(index.get(selected) || [])].reverse(), rows[0])}
            ${links.health?'<button class="outline" data-healthy="open">对照当天的身体数据</button>':''}
            ${review(rows, frame, start)}
            ${links.openTool?'<button class="outline" data-poster="open">生成本'+periods[period]+'全项目海报</button>':''}
          </div>
        </div>
        <p class="note">可查日期 ${range(start, today)} · 按活动开始日期统计已入库记录，空白日期不代表休息。</p>
      </div>`;
      const page = main.querySelector('.cal-page');
      page.querySelector('.cal-timezone').textContent = data.timezone;
      page.querySelector('.cal-month-pick').onchange = e => {
        if (!e.target.value || !e.target.checkValidity()) return;
        const target = day(e.target.value + '-01');
        if (!Number.isFinite(target)) return;
        selected = Math.max(start, Math.min(target, today));
        render('.cal-month-pick');
      };
      const type = page.querySelector('.cal-type');
      if (type) type.onchange = () => {
        subtype = type.value;
        filter = 'all';
        render('.cal-type');
      };
      page.onclick = e => {
        const button = e.target.closest('button');
        if (!button || button.disabled) return;
        const target = button.dataset;
        const chosen=date(selected).toISOString().slice(0,10);
        if(target.healthy)return links.health(chosen);
        if(target.poster)return links.openTool('render_periodic_training_poster',{cycle_type:period,anchor_date:chosen});
        if (target.session !== undefined) return openSession(data.activities[target.session].id);
        if (target.filter) {filter = target.filter; subtype = ''}
        if (target.period) period = target.period;
        if (target.day) selected = Number(target.day);
        if (target.jump === 'today') selected = today;
        else if (target.jump) {
          const d = date(selected), y = d.getUTCFullYear();
          const m = d.getUTCMonth() + (target.jump === 'prev' ? -1 : 1);
          const next = Math.min(first(y, m) + d.getUTCDate() - 1, first(y, m + 1) - 1);
          selected = Math.max(start, Math.min(next, today));
        }
        const key = Object.keys(target)[0];
        render(target.day ? '.cal-day[aria-pressed="true"]' : `[data-${key}="${target[key]}"]`);
      };
      page.onkeydown = e => {
        const delta = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7}[e.key];
        const button = e.target.closest('.cal-day');
        if (!delta || !button || e.metaKey || e.altKey || e.ctrlKey) return;
        e.preventDefault();
        selected = Math.max(start, Math.min(today, Number(button.dataset.day) + delta));
        render('.cal-day[aria-pressed="true"]');
      };
      if (focus) page.querySelector(focus)?.focus({preventScroll: true});
    }
    render();
  };
})();
