/* Private training log. Only projected fields enter labels, comparisons or charts. */
(() => {
  'use strict';
  const sports = {
    running: ['跑步', '#78edc1', 'running'], cycling: ['骑行','#79b4ff','cycling'],
    swimming: ['游泳','#c2a5fd','swimming'], triathlon: ['铁三','#ffbb72','wave'],
    other: ['其他','#b1c2ca','load']
  };
  const metrics = {
    pace_min_per_km: ['配速','/km',0,'#73ecc2'],
    pace_min_per_100m: ['百米配速','/100 m',0,'#c5adff'],
    speed_km_per_hour: ['速度','km/h',1,'#81c4ff'],
    avg_hr: ['平均心率','bpm',0,'#ff9992'], max_hr: ['最高心率','bpm',0,'#ff9992'],
    distance_m: ['距离','m',0,'#78edc1'], duration_min: ['时长','',0,'#78edc1'],
    avg_power_w: ['平均功率','W',0,'#ffbf7b'], max_power_w:['最大功率','W',0,'#ffbf7b'],
    normalized_power_w: ['标准化功率','W',0,'#ffbf7b'],
    training_load: ['训练负荷','',1,'#ffbf7b'], rpe: ['主观用力','/10',0],
    avg_speed_mps: ['设备均速','m/s',2], max_speed_mps:['设备最高速度','m/s',2],
    high_intensity_min: ['高强度时间','分钟',0],
    avg_cadence_rpm: ['平均频率','rpm',1,'#92ccff'],
    avg_cadence_spm: ['平均步频','步/分',0,'#92ccff'],
    elevation_gain_m: ['累计爬升','m',0,'#95d7ad'], elevation_loss_m: ['累计下降','m',0,'#95d7ad'],
    avg_temperature_c: ['设备均温','°C',1,'#ffc393'],
    calories: ['能量消耗','kcal',0], steps: ['步数','步',0], pool_length_m: ['泳池长度','m',1],
    recorded_sample_count: ['记录点','个',0], lap_count: ['上报圈数','圈',0],
    heart_rate_bpm_median: ['心率中位数','bpm',0,'#ff9992'],
    power_w_median: ['功率中位数','W',0,'#ffbf7b'],
    altitude_end_m: ['窗口末海拔','m',1,'#90d7b1'],
    net_grade_percent_estimate: ['估算净坡度','%',1,'#97d8b2'],
    recorded_grade_percent_median: ['记录坡度中位数','%',1,'#97d8b2'],
    device_temperature_c_median: ['设备温度中位数','°C',1,'#ffc393'],
    speed_mps_from_elapsed:['速度','m/s',2,'#78edc1'],
    elapsed_seconds:['覆盖时长','秒',1], distance_delta_m:['分段距离','m',1],
    sample_count:['采样点','个',0], altitude_start_m:['起始海拔','m',1],
    net_elevation_change_m:['净海拔变化','m',1], distance_start_m:['起始距离','m',1],
    distance_end_m:['结束距离','m',1], grade_percent:['对齐坡度','%',1,'#97d8b2'],
    coverage_percent:['对齐覆盖','%',1], device_temperature_c:['对齐设备温度','°C',1]
  };
  const output = sport => ({running:'pace_min_per_km',swimming:'pace_min_per_100m',cycling:'speed_km_per_hour'})[sport];
  const valid = Number.isFinite;
  const fmt = (v,d=0) => valid(v)?v.toLocaleString('zh-CN',{maximumFractionDigits:d}):'—';
  const sign = (v,d=1) => valid(v)?(v>0?'+':'')+fmt(v,d):'—';
  const esc = v => String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const symbol = icon => `<svg aria-hidden="true"><use href="#${icon}"/></svg>`;
  const sportMark = a => {
    const [,color,icon] = sports[a.sport]||sports.other;
    return `<span class="sport" style="--color:${color}">${symbol(icon)}</span>`;
  };
  const duration = minutes => {
    if(!valid(minutes))return '—';
    const s=Math.round(60*minutes),pad=v=>String(v).padStart(2,'0');
    return (s>=3600?Math.floor(s/3600)+':':'')+pad(Math.floor(s/60)%60)+':'+pad(s%60);
  };
  const distance = meters => !valid(meters)?'—':meters<1000?fmt(meters,1)+' m':fmt(meters/1000,2)+' km';
  const pace = k => k.startsWith('pace_');
  function value(v,k,unit=true){
    if(!valid(v))return '—';
    const text=pace(k)||k==='duration_min'?duration(v):fmt(v,metrics[k][2]);
    return text+(unit&&metrics[k][1]?' '+metrics[k][1]:'');
  }
  function stat(a,k){
    return `<div><small>${metrics[k][0]}</small><b>${k==='distance_m'?distance(a[k]):value(a[k],k)}</b></div>`;
  }

  // Count project days independently of missing metrics. The session and all
  // earlier observations use one unit and precision before comparing them.
  function milestones(a,activities,requested){
    if(!a.sport_type||['unknown','other'].includes(a.sport_type))return null;
    const rows=Array.from(activities).filter(r=>r.sport_type===a.sport_type&&r.date<a.date);
    const days=new Set(rows.map(r=>r.date)).size+1;
    function amount(r,key){
      const n=r[key],rounded=Math.round(n*(key==='duration_min'?60:1));
      return valid(n)&&Number.isSafeInteger(rounded)&&rounded>0?rounded:null;
    }
    const choices=['distance_m','duration_min'].filter(k=>amount(a,k)!==null);
    const key=choices.includes(requested)?requested:choices[0];
    const current=key?amount(a,key):null;
    const prior=key?rows.map(row=>({row,amount:amount(row,key)}))
      .filter(p=>p.amount!==null).sort((a,b)=>b.row.date.localeCompare(a.row.date)||b.row.time.localeCompare(a.row.time)):[];
    const ranked=prior.slice().sort((a,b)=>b.amount-a.amount);
    const peak=ranked[0],mid=Math.floor(ranked.length/2);
    const median=!peak?null:ranked.length%2?ranked[mid].amount:(ranked[mid-1].amount+ranked[mid].amount)/2;
    return {days,count:rows.length,choices,key,current,prior,peak,median,high:!!peak&&current>peak.amount};
  }

  function renderMilestone(host,a,activities,requested,changed){
    const m=milestones(a,activities.values(),requested);
    if(!m){host.remove();return}
    const label=esc(a.sport_label);
    const heading=`<b>${label} · 第 ${fmt(m.days)} 个训练日</b>`;
    if(!m.key||!m.count){
      host.innerHTML=heading+`<small>${m.count?'缺少本次有效的距离与时长，暂只计训练日。':'这是本机档案中该项目最早的训练日。'}</small>`;
      return;
    }
    const {key,current,peak,median,prior}=m;
    const isDistance=key==='distance_m',unit=isDistance?'最远':'最长';
    function render(n){
      if(isDistance)return n>=1000?fmt(n/1000,4)+' km':fmt(n,1)+' m';
      const h=Math.floor(n/3600),minutes=Math.floor(n/60)%60,s=n%60;
      return (h?h+' 小时 ':'')+(minutes?minutes+' 分 ':'')+(s?s+' 秒':'');
    }
    const recent=prior.slice(0,11).reverse();
    const ceiling=Math.max(current,...recent.map(p=>p.amount));
    const bar=n=>`<i style="height:${Math.max(5,100*n/ceiling).toFixed(1)}%"></i>`;
    const gap=peak?current-peak.amount:0;
    const title=!peak?'此前没有可对照的'+metrics[key][0]:
      m.high?`比此前${unit}的一次多 ${render(gap)}`:
      gap===0?`本次与此前${unit}记录持平`:
      prior.length<3?`此前${unit} ${render(peak.amount)}`:
      current===median?'与此前的单次中位数持平':
      `比此前单次中位数${current>median?'多':'少'} ${render(Math.abs(current-median))}`;
    const bars=recent.map(({row,amount})=>{
      const text=esc(row.date+' '+row.time)+' · '+render(amount);
      return `<button data-compare="${esc(row.id)}" data-point-text="${text}" aria-label="查看 ${text}">${bar(amount)}</button>`;
    }).join('');
    const reference=peak?`<button class="link hx-reference" data-compare="${esc(peak.row.id)}">此前${unit} · ${esc(peak.row.date)} ${symbol('chevron')}</button>`:'';
    host.innerHTML=`<div class="hx-days">${heading}
      ${m.choices.length>1?`<div class="switch" role="group" aria-label="对照指标">${m.choices.map(k=>
        `<button data-metric-choice="${k}" aria-pressed="${key===k}">${metrics[k][0]}</button>`).join('')}</div>`:''}</div>
      <div class="hx-record">
        <div><strong class="${m.high?'hx-high':''}">${title}</strong>
          <small class="hx-readout" aria-live="polite"></small></div>
        ${peak?`<div class="hx-recent" role="group" aria-label="最近 ${recent.length} 次有读数的训练与本次，选择柱形可打开历史训练">${bars}<span aria-hidden="true">${bar(current)}</span></div>`:''}
      </div>
      <div class="hx-baseline">${reference}
        <details><summary>统计依据</summary>
          <p>在本机所有已入库的同项目记录中，按档案日期去重计算训练日。对照只取 ${esc(a.date)} 前的记录，包含不同设备，不受筛选限制。</p>
          <p>此前 ${fmt(m.count)} 次中，${fmt(prior.length)} 次有可用${metrics[key][0]}，按${isDistance?'米':'秒'}取整后比较。${peak?`中位数 ${render(median)}，${unit} ${render(peak.amount)}。柱形从左到右按时间排列，最后一根为本次。`:''}</p>
          <p>只比较单次活动的总量，不据此判断能力或强度。</p>
        </details>
      </div>`;
    const readout=host.querySelector('.hx-readout');
    const base=`本次 ${render(current)}`+(peak?`　·　参照 ${fmt(prior.length)} 次`:'');
    readout.textContent=base;
    for(const b of host.querySelectorAll('[data-point-text]')){
      b.onpointerenter=b.onfocus=()=>readout.textContent=b.dataset.pointText;
      b.onpointerleave=b.onblur=()=>readout.textContent=base;
    }
    for(const b of host.querySelectorAll('[data-metric-choice]')){
      b.onclick=()=>{
        if(key===b.dataset.metricChoice)return;
        changed(b.dataset.metricChoice);
        renderMilestone(host,a,activities,b.dataset.metricChoice,changed);
        host.querySelector('[aria-pressed="true"]').focus({preventScroll:true});
      };
    }
  }
  function peerSummary(a, comparable, activities){
    if(!comparable?.metric||!metrics[comparable.metric])return '';
    const k=comparable.metric, enough=comparable.status==='descriptive', n=comparable.sample_count;
    const comparison=enough?
      `<div class="hx-comp"><small>本次${metrics[k][0]}</small><b>${value(comparable.current,k)}</b>
         <small>历史中位数</small><b>${value(comparable.median,k)}</b>
         <small>相对差值</small><b>${sign(comparable.difference_percent,2)}%</b></div>`
      :'<p class="note">当前数据缺少可比指标，或可参照的记录不足 3 次，未进行对比。</p>';
    const peers=comparable.evidence_ids.map(id=>activities.get(id)).filter(Boolean);
    return `<section class="panel"><div class="row"><h2>与过去的自己比较</h2><small>参照 ${n} 次</small></div>
      ${comparison}
      <p class="note">取此前 180 天同来源、同项目和同课型，距离及时长均相差不超过 20% 的最近 20 次记录。${pace(k)?'配速数值越小越快。':''}强度、路况与天气未控制，仅作描述。</p>
      ${peers.length?`<details class="hx-peers"><summary>查看和切换参照活动</summary>
        ${peers.map(row=>`<button data-compare="${esc(row.id)}"><span>${esc(row.date)} · ${esc(row.time)}</span>
           <span>${distance(row.distance_m)}</span><b>${value(row[k],k)}</b>${symbol('chevron')}</button>`).join('')}</details>`:''}
    </section>`;
  }
  function feedback(d){
    const aerobic=d.aerobic;
    if(!aerobic)return `<div class="notice"><h3>训练观察</h3>${d.feedback.map(v=>`<p>${esc(v)}</p>`).join('')}</div>`;
    const {coverage:c,data_basis:basis,core_dimensions:axes}=aerobic;
    const late=axes.late_endurance_maintenance.evidence;
    const refs=['强度控制','过程稳定性','后程耐力维持'];
    const source={timestamped_fit_intervals:'FIT 对齐区间',device_lap_averages:'设备分圈均值',summary_only:'活动汇总'}[basis]||'现有记录';
    const extra=valid(late.heart_rate_change_bpm)&&axes.late_endurance_maintenance.status!=='insufficient'?
      ` 后程心率变化 ${sign(late.heart_rate_change_bpm)} bpm。`:'';
    return `<div class="hx-observations">${d.feedback.map((v,i)=>`<div><h3>${refs[i]}</h3><p>${esc(v)}${i===2?extra:''}</p></div>`).join('')}</div>
      <p class="small muted hx-foot">${source} · 输出覆盖 ${fmt(c.output_coverage_percent,1)}% · 心率覆盖 ${fmt(c.hr_coverage_percent,1)}%${c.trace_truncated?' · 有未纳入的区间':''}</p>`;
  }
  function delta(comp){
    if(!valid(comp?.delta)||!metrics[comp.metric])return '—';
    const {metric:k,delta:n}=comp;
    if(pace(k))return sign(n*60,1)+' 秒'+metrics[k][1];
    return sign(n,1)+' '+metrics[k][1];
  }
  function table(rows,keys,minute=false){
    const fields=keys.filter(k=>rows.some(r=>valid(r[k])));
    const compare=!minute&&rows.some(r=>valid(r.comparison?.delta));
    const hrChange=!minute&&rows.some(r=>valid(r.comparison?.heart_rate_delta_bpm));
    const label=k=>metrics[k][0]+(metrics[k][1]?' ('+metrics[k][1]+')':'');
    return `<div class="table hx-table" tabindex="0"><table><thead><tr>
      <th>${minute?'第几分钟':'圈'}</th>${fields.map(k=>`<th>${label(k)}</th>`).join('')}
      ${compare?'<th>较前圈输出</th>':''}${hrChange?'<th>心率变化 (bpm)</th>':''}</tr></thead>
      <tbody>${rows.map((r,i)=>`<tr data-point="${i}"><td>${minute?r.offset_min+1:r.index}</td>
        ${fields.map(k=>`<td>${value(r[k],k,false)}</td>`).join('')}
        ${compare?`<td>${delta(r.comparison)}</td>`:''}${hrChange?`<td>${sign(r.comparison?.heart_rate_delta_bpm)}</td>`:''}</tr>`).join('')}
      </tbody></table></div>`;
  }
  const lapKeys=['distance_m','duration_min','pace_min_per_km','pace_min_per_100m','speed_km_per_hour','avg_hr','max_hr',
    'avg_power_w','avg_cadence_rpm','avg_cadence_spm','elevation_gain_m','elevation_loss_m','avg_temperature_c','grade_percent','coverage_percent','device_temperature_c'];
  const minuteKeys=['heart_rate_bpm_median','pace_min_per_km','pace_min_per_100m','speed_km_per_hour',
    'power_w_median','speed_mps_from_elapsed','altitude_end_m','net_grade_percent_estimate',
    'recorded_grade_percent_median','device_temperature_c_median','distance_delta_m','elapsed_seconds',
    'sample_count','altitude_start_m','net_elevation_change_m','distance_start_m','distance_end_m'];
  function observationRows(d){
    return d.laps.map(row=>({...row,...(row.aligned_environment?{
      grade_percent:row.aligned_environment.grade_percent,coverage_percent:row.aligned_environment.coverage_percent,
      device_temperature_c:row.aligned_environment.device_temperature_c}:{} )}));
  }
  function chart(node,d){
    const laps=observationRows(d), mins=d.windows.filter(w=>valid(w.offset_min));
    const lapMetrics=[output(d.activity.sport),'avg_hr','max_hr','avg_power_w','avg_cadence_rpm','avg_cadence_spm',
      'elevation_gain_m','elevation_loss_m','avg_temperature_c','grade_percent','distance_m','duration_min'];
    const options=(rows,keys)=>keys.filter(k=>k&&metrics[k]?.[3]&&rows.some(r=>valid(r[k])));
    const windowKeys=options(mins,minuteKeys),splitKeys=options(laps,lapMetrics);
    if(!windowKeys.length&&!splitKeys.length){node.remove();return}
    let minute=windowKeys.length>0&&(!splitKeys.length||mins.length>1);
    let key;
    function refresh(){
      const rows=minute?mins:laps,keys=minute?windowKeys:splitKeys;
      if(!keys.includes(key))key=keys[0];
      const [label,unit,,color]=metrics[key];
      const points=rows.map((r,i)=>({x:minute?r.offset_min+1:r.index,y:r[key],i}));
      const values=points.filter(p=>valid(p.y)).map(p=>p.y);
      const min=Math.min(...values),max=Math.max(...values),span=(max-min)||Math.max(.1,max*.08);
      const scaleY=v=>max===min?50:pace(key)?8+84*(v-min)/span:92-84*(v-min)/span;
      const first=points[0].x,last=points.at(-1).x;
      const scaleX=x=>first===last?50:(x-first)/(last-first)*100;
      const lines=[];let previous=null;
      for(const p of points){
        if(!valid(p.y)){previous=null;continue}
        if(!previous||previous.x+1!==p.x)lines.push([]);
        lines.at(-1).push([scaleX(p.x),scaleY(p.y)]);previous=p;
      }
      const grid=[max,(min+max)/2,min];
      if(pace(key))grid.reverse();
      const desc=(minute?'FIT 分钟窗口，缺失时断开。速度与配速采用窗口经过时间，设备温度仅供参考。':'按设备圈顺序展示，圈长可能不同。')+(pace(key)?'配速越快，位置越高。':'');
      node.innerHTML=`<div class="row hx-plot-head"><h2>训练过程</h2>
        ${windowKeys.length&&splitKeys.length?`<div class="switch"><button data-src="time" aria-pressed="${minute}">分钟</button><button data-src="laps" aria-pressed="${!minute}">分圈</button></div>`:''}
        <select aria-label="图表指标">${keys.map(k=>`<option value="${k}" ${key===k?'selected':''}>${metrics[k][0]}${metrics[k][1]?' · '+metrics[k][1]:''}</option>`).join('')}</select></div>
        <div class="hx-values" style="--hue:${color}" aria-live="off"></div>
        <div class="hx-plot" style="--hue:${color}" role="slider" tabindex="0" aria-label="${label}，方向键查看各段" aria-valuemin="1" aria-valuemax="${points.length}">
          ${(min===max?[max]:grid).map(v=>`<div class="hx-rule" style="top:${scaleY(v)}%"><span>${value(v,key,false)}</span></div>`).join('')}
          <svg aria-hidden="true" viewBox="0 0 100 100" preserveAspectRatio="none">
            <defs><linearGradient id="histShade" x1="0" x2="0" y1="0" y2="1"><stop stop-color="${color}" stop-opacity=".26"/><stop offset="100%" stop-color="${color}" stop-opacity="0"/></linearGradient></defs>
            ${lines.filter(l=>l.length>1).map(l=>`<path d="M${l.join(' L')} L${l.at(-1)[0]},100 L${l[0][0]},100 Z" fill="url(#histShade)" stroke="none" />
              <path d="M${l.join(' L')}" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>`).join('')}
          </svg>
          ${lines.filter(l=>l.length===1).map(l=>`<i class="hx-isolated" style="left:${l[0][0]}%;top:${l[0][1]}%"></i>`).join('')}
          <div class="hx-marker"><i></i></div>
          <div class="hx-axis"><span>${first}${minute?' 分':' 圈'}</span><span>${last===first?'':last+(minute?' 分':' 圈')}</span></div>
        </div>
        <small>${desc}${minute&&d.windows_truncated?' 设备记录过长，仅展示已解析的部分。':''}</small>`;
      let pos=-1;
      const plot=node.querySelector('.hx-plot'),line=node.querySelector('.hx-marker');
      function focus(i){
        if(i===pos||i<0||i>=points.length||!node.isConnected)return;
        pos=i;const p=points[i],r=rows[i],measure=value(p.y,key);
        line.style.left=scaleX(p.x)+'%';line.firstChild.hidden=!valid(p.y);
        if(valid(p.y))line.firstChild.style.top=scaleY(p.y)+'%';
        const title='第 '+p.x+(minute?' 分钟':' 圈');
        plot.setAttribute('aria-valuenow',i+1);plot.setAttribute('aria-valuetext',title+' '+measure);
        const extra=(minute?['heart_rate_bpm_median','speed_mps_from_elapsed','power_w_median','altitude_end_m']:['distance_m','duration_min','avg_hr','avg_power_w'])
          .filter(k=>k!==key&&valid(r[k])).map(k=>`<span>${metrics[k][0]} ${value(r[k],k)}</span>`).join('');
        node.querySelector('.hx-values').innerHTML=`<small>${title}</small><b>${measure}</b>${extra}`;
        const target=node.parentElement.querySelector(minute?'.hx-windows':'.hx-laps');
        if(target){
          target.querySelector('tr.hx-active')?.classList.remove('hx-active');
          target.querySelector('[data-point="'+i+'"]')?.classList.add('hx-active');
        }
      }
      function hover(e){
        const box=plot.getBoundingClientRect();
        const x=first+(last-first)*(e.clientX-box.left)/box.width;
        focus(points.reduce((best,p)=>Math.abs(p.x-x)<Math.abs(best.x-x)?p:best,points[0]).i);
      }
      plot.onpointermove=hover;plot.onpointerdown=hover;
      plot.onkeydown=e=>{
        if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();focus(pos+(e.key==='ArrowLeft'?-1:1))}
      };
      node.querySelectorAll('[data-src]').forEach(b=>b.onclick=()=>{minute=b.dataset.src==='time';refresh()});
      node.querySelector('select').onchange=e=>{key=e.target.value;refresh()};
      focus(points.findLastIndex(p=>valid(p.y)));
    }
    refresh();
  }

  function routeReview(a){
    if(a.sport!=='running')return '';
    return `<section class="panel hx-route">
      <div class="row"><div><h2>同路线复盘</h2><small>本次 · ${esc(a.date)}　${esc(a.time)} · ${distance(a.distance_m)}</small></div>
        <button type="button" class="outline" id="hx-route-find">找相似路线</button></div>
      <div id="hx-route-results" role="status"></div>
      <details class="hx-rulebook"><summary>怎么判断路线相似</summary>
        <p>只查本次之前日期的跑步。两次至少各 800 米，记录里程相差不超过本次的 6%。排除采样过稀、定位跳点、缺口过大或轨迹与记录里程明显不符的活动。</p>
        <p>对应起点和终点分别相距不超过 100 米。沿实际轨迹按等比例里程取样，至少 90% 的对应点相距不超过 60 米，中位偏移不超过 35 米，最大偏移不超过 200 米。至少 90% 可判方向的点前进夹角不超过 60°。</p>
        <p>相近点占比不代表道路重合率。平行道路、折返或重复绕圈可能误匹配，起点不同也可能漏掉同一路线。仅在本机计算。</p>
      </details>
    </section>`;
  }
  function routeResult(host,report,a,byId){
    const unavailable={
      no_gps:'当前活动没有可用的 GPS 轨迹。室内训练、定位未记录或同步尚未补全都可能导致缺失。',
      insufficient_gps:'里程、定位质量或日期不满足匹配要求，无法判断是否跑过相似路线。',
      no_matches:report.prior_count?
        '已检查此前 '+fmt(report.prior_count)+' 条定位轨迹，暂未找到符合条件的路线。':'此前日期没有可供匹配的跑步轨迹。'
    };
    host.replaceChildren();
    if(report.status!=='matched'){
      host.textContent=unavailable[report.status]||'暂时无法判断，请稍后再试。';
      return;
    }
    const peers=report.matches.filter(p=>byId.has(p.id));
    if(!peers.length){host.textContent='活动记录有变化，请刷新网页后重试。';return}
    const picker=document.createElement('select'),compare=document.createElement('div');
    picker.setAttribute('aria-label','选择相似路线的历史活动');
    for(const [i,match] of peers.entries()){
      const prev=byId.get(match.id);
      picker.add(new Option(prev.date+' '+prev.time+'  ·  '+distance(prev.distance_m)+'  ·  中位偏移 '+fmt(match.median_offset_m,1)+' m',String(i)));
    }
    host.innerHTML=`<div class="hx-route-head"><b>找到 ${peers.length} 次相似跑步</b><small>按相近点占比和偏移排序</small></div>`;
    host.append(picker,compare);
    function show(){
      const match=peers[Number(picker.value)],prev=byId.get(match.id);
      const pairs=[
        ['pace_min_per_km','配速',60,' 秒/km'],['avg_hr','平均心率',1,' bpm'],['distance_m','距离',1,' m']
      ];
      const bars=pairs.map(([key,title,scale,unit])=>{
        const left=a[key],right=prev[key],has=valid(left)&&valid(right)&&left>0&&right>0;
        const ratio=v=>has?(v/Math.max(left,right)*100).toFixed(2)+'%':'0%';
        const display=v=>!valid(v)||v<=0?'—':key==='distance_m'?distance(v):value(v,key);
        const row=v=>`<span>${display(v)}<i style="width:${ratio(v)}"></i></span>`;
        return `<div><small>${title}</small>${row(left)}${row(right)}<strong>${has?sign((left-right)*scale,1)+unit:'—'}</strong></div>`;
      }).join('');
      compare.innerHTML=`<div class="hx-route-meta">
        <span>相近点 ${fmt(match.near_percent,1)}%</span><span>中位偏移 ${fmt(match.median_offset_m,1)} m</span><span>方向相近 ${fmt(match.direction_percent,1)}%</span>
      </div>
      <div class="hx-route-pairs">
        <div><small>指标</small><small>本次</small><small>${esc(prev.date)}</small><small>本次减历史</small></div>${bars}
      </div>
      <div class="row hx-route-jump"><small>配速数值越小越快。设备、天气和训练目的可能不同，单次差异不能说明能力进步。</small>
        <button class="link" data-compare="${esc(match.id)}">查看这次训练 ${symbol('chevron')}</button></div>`;
    }
    picker.onchange=show;
    show();
  }
  function details(a,d,activities,device){
    const sport=a.sport;
    const timeOnly=sport==='other'&&!(a.distance_m>0);
    const main=timeOnly?
      ['duration_min',...['avg_hr','max_hr','calories','training_load','steps'].filter(k=>valid(a[k])).slice(0,3)]:
      ['distance_m','duration_min',output(sport),'avg_hr'].filter(Boolean);
    const extras=Object.keys(metrics).filter(k=>!main.includes(k)&&valid(a[k]));
    const featured=extras.filter(k=>!(timeOnly&&k==='distance_m')).slice(0,4);
    const source=({partial:'详情不完整',complete:'详情已入库',summary_only:'活动摘要'})[a.detail_status];
    const split=observationRows(d);
    const history=d.halves;
    const labels=`${esc(a.sport_label)} · ${esc(d.type)}`;
    return `<article class="panel hx-summary">
      <div class="row"><div class="identity">${sportMark(a)}<div><h2>${a.name?esc(a.name):labels}</h2>
        <small>${a.name?labels+' · ':''}${esc(a.date)} ${esc(a.time)}</small></div></div>
        <span class="hx-source">${esc(device||a.source_label)}</span></div>
      <div class="hx-stat">${main.map(k=>stat(a,k)).join('')}</div>
      <div class="hx-milestone" style="--tint:${(sports[sport]||sports.other)[1]}"></div>
      <div class="hx-more">${featured.map(k=>stat(a,k)).join('')}</div>
      <div class="row hx-actions"><button class="link" data-more="analysis">专项分析 ${symbol('chevron')}</button>
        ${sport==='running'?'<button class="link" data-more="map">查看跑步地图 '+symbol('chevron')+'</button>':''}
        <button class="link" data-more="plan">课表核对 ${symbol('chevron')}</button>
        <button class="link" data-more="device">设备详情 ${symbol('chevron')}</button></div>
      <details><summary>完整活动指标 · ${source||'本机记录'}</summary>
        <div class="hx-more">${[...main,...extras].map(k=>stat(a,k)).join('')}</div>
        <p class="note">数据源 ${esc(a.source_label)} · 原项目 ${esc(a.sport_type)}。配速与时速按活动总距离和已记录时长计算。</p>
      </details></article>
      <section class="panel hx-chart"></section>
      ${routeReview(a)}
      <section class="panel hx-execution"><div class="row"><h2>本次表现</h2><small>${esc(d.type)}</small></div>${feedback(d)}
       ${history?.status==='descriptive'?`<p class="note">等圈数前后两组${metrics[history.metric][0]}中位数分别为 ${value(history.first_half_median,history.metric)}、${value(history.second_half_median,history.metric)}。后组相对差值 ${sign(history.difference_percent,2)}%。</p>`:''}
       ${d.gaps.length?`<p class="note warning">${d.gaps.map(esc).join('。')}。</p>`:''}</section>
      ${peerSummary(a,d.comparable,activities)}
      <section class="panel hx-laps"><div class="row"><h2>设备分圈</h2><small>已读取 ${d.laps.length} 圈</small></div>
        ${split.length?table(split,lapKeys):'<p class="note">没有设备分圈记录，未拆分或推算圈段。</p>'}
        ${split.length>1?'<p class="note">相邻圈差值仅在圈长可比且数据充分时显示。不同训练意图和地形会影响结果。</p>':''}
      </section>
      ${d.windows.length?`<details class="panel hx-windows"><summary>FIT 分钟窗口 · ${d.windows.length} 段${d.windows_truncated?' · 部分记录':''}</summary>
        <p class="note">以记录开始时刻为起点，只展示可用的窗口和观测值。未采集的时间不填补。</p></details>`:''}`;
  }

  if(typeof window==='undefined'){module.exports={milestones,renderMilestone};return}
  window.renderHistory=(data,options)=>{
    const host=document.getElementById('main');
    const {id,api,ask,openTool,openMap,deviceLabels=new Map(),selectedHardware=''}=options;
    const all=data.activities,byId=new Map(all.map(a=>[a.id,a]));
    const saved=options.restore;
    let current=saved?.id||id||'', epoch=0, rows=[],metric=saved?.metric,origin=saved?.origin;
    const root=document.createElement('div');
    root.className='hx';
    host.replaceChildren(root);
    const q=selector=>root.querySelector(selector);
    const distinct=(field)=>[...new Set(all.map(a=>a[field]).filter(Boolean))];
    const opts=arr=>arr.map(([k,v])=>`<option value="${esc(k)}">${esc(v)}</option>`).join('');
    const types=[...new Map(all.map(a=>[a.sport_type,a.sport_label]))].sort((a,b)=>a[1].localeCompare(b[1],'zh'));
    const hardware=[...new Set([...all.map(a=>deviceLabels.get(a.id)),selectedHardware].filter(Boolean))];
    root.innerHTML=`<div class="row head"><div class="title"><h1>训练分析</h1>
      <span>${all.length?esc(all.at(-1).date)+' 至 '+esc(all[0].date)+' · ':''}共 ${fmt(all.length)} 次</span></div>
      <button id="coach" class="primary" disabled>${symbol('star')} DeepSeek 解读</button></div>
      <div class="hx-grid">
        <aside class="panel hx-side">
          <div class="row"><h2>训练记录</h2><button class="link" id="hx-reset">重置筛选</button></div>
          <input id="hx-search" type="search" placeholder="搜索名称、日期或项目" aria-label="搜索训练记录">
          <div class="hx-filter">
            <select id="sport" aria-label="运动项目"><option value="">全部项目</option>
              ${opts(Object.entries(sports).filter(([k])=>all.some(a=>a.sport===k)).map(([k,v])=>[k,v[0]]))}
              ${types.length?`<optgroup label="设备项目">${opts(types.map(([k,v])=>['kind:'+k,v]))}</optgroup>`:''}
            </select>
            <select id="days" aria-label="时间范围"><option value="">全部历史</option>
              ${opts([7,28,90,365].map(n=>[n,'近 '+n+' 天']))}
              ${opts([...new Set(all.map(a=>a.date.slice(0,4)))].map(y=>['year:'+y,y+' 年']))}
              <option value="custom">自定义日期</option></select>
          </div>
          <div class="hx-dates" hidden><label>从<input type="date" id="hx-start" min="${esc(data.start_date)}" max="${esc(data.date)}"></label>
           <label>至<input type="date" id="hx-end" min="${esc(data.start_date)}" max="${esc(data.date)}"></label></div>
          <div class="hx-filter">
            <select id="hx-device" aria-label="设备和数据来源"><option value="">全部设备与来源</option>
              ${hardware.length?`<optgroup label="记录设备">${opts(hardware.map(v=>['hardware:'+v,v]))}</optgroup>`:''}
              <optgroup label="数据来源">${opts(distinct('source_label').map(v=>[v,v]))}</optgroup></select>
            <select id="hx-sort" aria-label="排序"><option value="date">最新在前</option><option value="asc">最早在前</option>
              <option value="duration_min">时长最长</option><option value="distance_m">距离最长</option><option value="training_load">负荷最高</option></select>
          </div>
          <p class="small muted" id="count" role="status"></p>
          <div class="hx-list" id="list"></div>
        </aside>
        <div class="hx-detail" id="detail"></div>
      </div>`;
    const list=q('#list'),panel=q('#detail'),coach=q('#coach'),scope=q('#days');
    const controls=[...q('.hx-side').querySelectorAll('select,input')];
    function remember(){
      options.remember?.({
        id:current,metric,origin,scrollTop:list.scrollTop,
        filters:Object.fromEntries(controls.map(node=>[node.id,node.value]))
      });
    }
    if(saved){
      for(const node of controls){
        if(typeof saved.filters?.[node.id]!=='string')continue;
        node.value=saved.filters[node.id];
        if(node.selectedIndex===-1)node.selectedIndex=0;
      }
    }else if(selectedHardware)q('#hx-device').value='hardware:'+selectedHardware;
    panel.onclick=e=>{
      if(e.target.closest('#hx-back')&&origin){
        const wanted=origin.id;
        metric=origin.metric;
        origin=null;
        load(wanted,true);
        return;
      }
      const button=e.target.closest('button[data-compare]');
      if(!button)return;
      const wanted=button.dataset.compare;
      if(!byId.has(wanted))return;
      if(!origin)origin={id:current,metric};
      load(wanted,true);
    };
    function load(id,scroll=false){
      const previous=current;
      current=id;
      for(const b of list.querySelectorAll('button'))b.setAttribute('aria-pressed',String(b.dataset.id===current));
      const selected=list.querySelector('[aria-pressed="true"]');
      if(selected){
        const box=selected.getBoundingClientRect(),viewport=list.getBoundingClientRect();
        if(box.top<viewport.top||box.bottom>viewport.bottom)list.scrollTop+=box.top-viewport.top;
      }
      remember();
      if(scroll&&root.isConnected){
        const top=panel.getBoundingClientRect().top;
        if(top<0||window.innerWidth<=880)window.scrollBy(0,top-12);
      }
      // A change that leaves the current detail intact should not decode FIT again.
      if(id&&id===previous&&panel.dataset.loaded===id){
        if(!origin)q('.hx-return')?.remove();
        return;
      }
      const ticket=++epoch;
      coach.disabled=true;
      panel.dataset.loaded='';
      if(!id){
        panel.innerHTML=all.length?'<div class="panel empty">当前范围暂无训练记录。请调整日期或项目。</div>':
          '<div class="panel empty">尚未记录训练。同步设备后，即可在这里查看分圈与同项目历史。<br><button id="hx-connect" class="outline">查看设备与同步</button></div>';
        if(!all.length)q('#hx-connect').onclick=()=>route('devices');
        return;
      }
      const row=byId.get(id);
      const back=origin&&byId.has(origin.id)?
        `<div class="row hx-return"><button class="link" id="hx-back">‹ 回到 ${esc(byId.get(origin.id).date)} 的训练</button><small>${selected?'参照训练':'参照训练 · 超出当前筛选范围'}</small></div>`:'';
      panel.innerHTML=back+'<div class="panel empty">正在读取训练记录和分圈…</div>';
      api('session?id='+encodeURIComponent(id)).then(d=>{
        if(ticket!==epoch||!root.isConnected)return;
        const activity={...row,...d.activity};
        panel.innerHTML=back+details(activity,d,byId,deviceLabels.get(id));
        renderMilestone(q('.hx-milestone'),activity,byId,metric,key=>{metric=key;remember()});
        coach.disabled=false;
        chart(q('.hx-chart'),d);
        panel.dataset.loaded=id;
        const windows=q('.hx-windows');
        if(windows)windows.ontoggle=()=>{
          if(windows.open&&!windows.querySelector('table'))windows.insertAdjacentHTML('beforeend',table(d.windows,minuteKeys,true));
        };
        const find=q('#hx-route-find'),results=q('#hx-route-results');
        async function compareRoute(initial){
          find.disabled=true;
          results.textContent='正在本机比对历史跑步。首次解析轨迹可能需要约 15 秒。';
          try{
            const report=initial||await api('route-peers?id='+encodeURIComponent(id));
            if(ticket===epoch&&results.isConnected)routeResult(results,report,activity,byId);
          }catch{
            if(ticket===epoch&&results.isConnected)results.textContent='暂未完成比对，请稍后重试。';
          }finally{find.disabled=false}
        }
        if(find){
          find.onclick=()=>compareRoute();
          if(options.review&&options.id===id&&ticket===1&&!saved){
            compareRoute(options.initialMatches);
            q('.hx-route').scrollIntoView({block:'center'});
          }
        }
        panel.querySelectorAll('[data-more]').forEach(b=>b.onclick=()=>{
          switch(b.dataset.more){
            case 'map':openMap(id);break;
            case 'plan':openTool('preview_plan_execution',{activity_id:id});break;
            case 'analysis':openTool('analyze_session',{record_id:id});break;
            case 'device':openTool('get_activity_detail',{record_id:id});break;
          }
        });
      }).catch(err=>{
        if(ticket===epoch&&root.isConnected){
          panel.innerHTML=back+`<div class="panel empty">${esc(err.message)}<br><button class="outline">重新读取</button></div>`;
          panel.querySelector('.empty button').onclick=()=>load(id);
        }
      });
    }
    function filter(restore=false){
      if(!restore)origin=null;
      const sport=q('#sport').value,device=q('#hx-device').value,sort=q('#hx-sort').value;
      const search=q('#hx-search').value.toLowerCase().trim(),range=scope.value;
      const start=q('#hx-start').value,end=q('#hx-end').value;
      q('.hx-dates').hidden=range!=='custom';
      const invalid=range==='custom'&&start&&end&&start>end;
      rows=invalid?[]:all.filter(a=>{
        if(sport&&sport!==a.sport&&sport!=='kind:'+a.sport_type)return false;
        if(device&&(device.startsWith('hardware:')?deviceLabels.get(a.id)!==device.slice(9):a.source_label!==device))return false;
        if(range==='custom'&&((start&&a.date<start)||(end&&a.date>end)))return false;
        if(range.startsWith('year:')&&a.date.slice(0,4)!==range.slice(5))return false;
        if(Number(range)>0&&(Date.parse(data.date)-Date.parse(a.date))/86400000>=Number(range))return false;
        const text=[a.name,a.sport_label,a.sport_type,a.date,a.source_label,a.time,deviceLabels.get(a.id)].join(' ').toLowerCase();
        return !search||text.includes(search);
      });
      if(sort==='asc')rows.reverse();
      else if(sort!=='date')rows.sort((a,b)=>(b[sort]??-1)-(a[sort]??-1));
      const timed=rows.filter(r=>valid(r.duration_min));
      q('#count').textContent=invalid?'开始日期不能晚于结束日期':fmt(rows.length)+' 次'+(timed.length?' · '+(timed.length===rows.length?'':'已知 ')+fmt(timed.reduce((n,r)=>n+r.duration_min,0)/60,1)+' 小时':'');
      list.innerHTML=rows.map(a=>`<button class="hx-log" data-id="${esc(a.id)}">
        ${sportMark(a)}<span><b>${esc(a.sport_label)}</b><small>${esc(a.date)} ${esc(a.time)}</small></span>
        <span>${a.sport==='other'&&!(a.distance_m>0)?`<b>${duration(a.duration_min)}</b><small>时长</small>`:
          `<b>${distance(a.distance_m)}</b><small>${duration(a.duration_min)}</small>`}</span>
        ${a.name||deviceLabels.get(a.id)?`<span class="hx-caption" title="${esc(a.name)}">${esc([deviceLabels.get(a.id),a.name].filter(Boolean).join(' · '))}</span>`:''}</button>`).join('')||'<p class="empty">没有匹配的记录</p>';
      if(restore&&saved)list.scrollTop=saved.scrollTop||0;
      if(origin&&(!byId.has(current)||!byId.has(origin.id)))origin=null;
      if(restore&&origin)load(current);
      else load(rows.find(a=>a.id===current)?.id||rows[0]?.id||'');
    }
    function reset(id){
      for(const node of root.querySelectorAll('.hx-side select,.hx-side input')){
        if(node.tagName==='SELECT')node.selectedIndex=0;else node.value='';
      }
      current=id||'';filter();
    }
    list.onclick=e=>{const b=e.target.closest('button[data-id]');if(b){origin=null;load(b.dataset.id,true)}};
    let timer;
    q('#hx-search').oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>{if(root.isConnected)filter()},180)};
    q('.hx-side').querySelectorAll('select,input[type="date"]').forEach(n=>n.onchange=()=>{
      if(n.id==='hx-sort'){current='';list.scrollTop=0}
      filter();
    });
    q('#hx-reset').onclick=()=>reset();
    coach.onclick=()=>{if(current)ask(current)};
    filter(true);
  };
})();
