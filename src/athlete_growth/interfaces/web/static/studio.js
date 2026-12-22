/* Local dashboard, private profile, data sources and longitudinal records. */
window.TrimateStudio=(()=>{
  'use strict';
  const el=id=>document.getElementById(id);
  const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const finite=Number.isFinite, number=(x,n=0)=>finite(x)?x.toLocaleString('zh-CN',{maximumFractionDigits:n}):'—';
  const mins=m=>finite(m)?(m>=59.5?Math.floor(Math.round(m)/60)+' 时 ':'')+(Math.round(m)%60)+' 分':'—';
  const pace=m=>finite(m)?Math.floor(Math.round(m*60)/60)+'′'+String(Math.round(m*60)%60).padStart(2,'0')+'″':'—';
  const when=s=>s?esc(s.slice(0,16).replace('T',' ')):'未记录';
  const weekdays=['周一','周二','周三','周四','周五','周六','周日'];
  const stamp=s=>s+' · '+weekdays[(new Date(s+'T00:00Z').getUTCDay()+6)%7];
  const shift=(d,n)=>new Date(Date.parse(d)+86400000*n).toISOString().slice(0,10);
  const age=(a,b)=>Math.round((Date.parse(a)-Date.parse(b))/86400000);
  const symbols={running:['跑步','running','#5af1b8'],cycling:['骑行','cycling','#63adff'],swimming:['游泳','swimming','#baa1ff'],triathlon:['铁三','wave','#ffb774'],other:['其他','load','#f59898']};
  const icon=k=>'<svg aria-hidden="true"><use href="#'+k+'"/></svg>';
  const emit=(t,name,cls='link')=>'<button class="'+cls+'" data-job="'+name+'">'+t+'</button>';
  const nav=(label,id,cls='link')=>'<button class="'+cls+'" data-jump="'+id+'">'+label+'</button>';
  const title=(s,meta,actions='')=>`<div class="row head st-head"><div class="title"><h1>${s}</h1><span>${meta}</span></div><div class="st-actions">${actions}</div></div>`;
  const sourceNames={'garmin-cn':'佳明中国区','garmin-global':'佳明国际区',file:'文件导入',local:'本机记录','apple-health':'苹果健康',coros:'高驰',suunto:'松拓',zepp:'华米','huawei-health':'华为运动健康'};
  const asSource=s=>Object.hasOwn(sourceNames,s)?sourceNames[s]:esc(s);
  const flag=v=>v===true?'是':v===false?'否':'未记录';
  const cache=new Map();
  function clear(){cache.clear()}
  function fetchOnce(s,key){
    if(!cache.has(key)){
      const req=s.api(key).catch(e=>{if(cache.get(key)===req)cache.delete(key);throw e});
      cache.set(key,req);
    }
    return cache.get(key);
  }
  const head=(name,action='')=>`<div class="row st-section"><h2>${name}</h2>${action}</div>`;
  const metric=(label,value,unit='',sub='')=>`<div class="st-metric"><small>${label}</small><strong>${value} <small>${unit}</small></strong>${sub?'<small>'+sub+'</small>':''}</div>`;
  const line=(k,v)=>`<div class="st-line"><span>${k}</span><b>${v}</b></div>`;
  function sum(rows,key,divisor=1){
    const recorded=rows.map(r=>r[key]).filter(finite);
    return recorded.length?recorded.reduce((a,b)=>a+b,0)/divisor:null;
  }
  function session(r){
    const [label,glyph,c]=symbols[r.sport];
    return `<button class="st-activity activity" data-session="${esc(r.id)}" style="--tint:${c}">
      <span class="st-icon">${icon(glyph)}</span><span><b>${esc(r.sport_label||label)}</b><small>${esc(r.date)} · ${esc(r.time)}</small></span>
      <span>${finite(r.distance_m)?number(r.distance_m/1000,2)+' km':'—'}<small>${mins(r.duration_min)}</small></span>${icon('chevron')}</button>`;
  }
  function dial(host,d,s){
    const days=new Map();
    for(const r of d.activities){
      if(!days.has(r.date))days.set(r.date,[]);
      days.get(r.date).push(r);
    }
    const years=[...new Set(d.activities.map(r=>r.date.slice(0,4)))];
    const picker=el('season');
    for(const year of years)picker.add(new Option(year+' 年',year));
    if([...picker.options].some(o=>o.value===s.state.season))picker.value=s.state.season;
    function update(){
      s.state.season=picker.value;
      const roll=picker.value.startsWith('d');
      const end=roll?d.date:[d.date,picker.value+'-12-31'].sort()[0];
      const start=roll?shift(end,1-Number(picker.value.slice(1))):picker.value+'-01-01';
      const length=age(end,start)+1;
      const period=d.activities.filter(r=>r.date>=start&&r.date<=end);
      if(!period.some(r=>r.sport===s.state.sport))s.state.sport='';
      const focus=s.state.sport,accept=r=>!focus||r.sport===focus;
      const rows=period.filter(accept);
      const daily=Array.from({length},(_,i)=>(days.get(shift(start,i))||[]).filter(accept));
      const totals=daily.map(rs=>sum(rs,'duration_min')||0);
      const top=Math.max(60,...totals), count=daily.filter(a=>a.length).length;
      const stroke=Math.min(6,500/length);
      const point=(i,r)=>[160+r*Math.sin(i*2*Math.PI/length),160-r*Math.cos(i*2*Math.PI/length)].map(n=>n.toFixed(2)).join(',');
      let paths='';
      for(let i=0;i<length;i++){
        let at=82, span=8+53*Math.sqrt(totals[i]/top);
        paths+='<path d="M'+point(i,82)+'L'+point(i,90)+'" stroke="#30505a"/>';
        const total=totals[i];
        for(const row of daily[i]){
          const endR=at+span*(total?(row.duration_min||0)/total:1/daily[i].length);
          paths+='<path stroke="'+symbols[row.sport][2]+'" d="M'+point(i,at)+'L'+point(i,endR)+'"/>';at=endR;
        }
      }
      const ticks=Array.from({length:12},(_,j)=>'<path d="M'+point(j*length/12,148)+'L'+point(j*length/12,152)+'"/>').join('');
      const dist=sum(rows,'distance_m',1000),minutes=sum(rows,'duration_min');
      const parts=Object.entries(symbols).map(([key,[label,glyph,c]])=>{
        const same=period.filter(r=>r.sport===key);
        if(!same.length)return '';
        return `<button class="st-sport" data-orb-filter="${key}" aria-pressed="${key===focus}" style="--tint:${c}">${icon(glyph)}<span>${label}</span><small>${number(same.length)} 次</small><b>${mins(sum(same,'duration_min'))}</b></button>`;
      }).join('');
      host.innerHTML=`<div class="orb" tabindex="0" role="slider" aria-label="按天查看训练，方向键切换，回车查看详情" aria-valuemin="1" aria-valuemax="${length}" aria-valuenow="${length}">
        <svg viewBox="0 0 320 320" aria-hidden="true">
        <circle cx="160" cy="160" r="151" stroke="#376066" stroke-width=".5" stroke-dasharray="1 5"/>
        <circle cx="160" cy="160" r="75" stroke="#294f4a" stroke-width=".75"/>
        <g stroke="#769897" stroke-width="1.4">${ticks}</g>
        <g stroke-width="${stroke}" stroke-linecap="round">${paths}</g>
        <g id="needle" stroke="#fff" stroke-linecap="round" stroke-width="2"></g>
        </svg><div class="orb-info"></div>
      </div>
      <div class="st-season">
        <span class="st-dates">${focus?symbols[focus][0]+' · ':''}${start.replaceAll('-','.')} — ${end.replaceAll('-','.')}</span>
        <div class="st-total">${number(dist,1)} <small>km</small></div>
        <div class="st-hours">${number(rows.length)} 次训练 <span>·</span> ${mins(minutes)}</div>
        <div class="st-sports">${parts||'<p class="note">这段时间尚无活动</p>'}</div>
        <div class="st-legend">${focus?'再次点击项目可恢复全部':'点项目筛选，点年轮回看当天'}${rows.some(r=>!finite(r.distance_m)||!finite(r.duration_min))?'。仅汇总已记录数值':''}</div>
      </div>`;
      host.querySelectorAll('[data-orb-filter]').forEach(b=>b.onclick=()=>{
        const key=b.dataset.orbFilter;
        s.state.sport=key===focus?'':key;update();
        host.querySelector('[data-orb-filter="'+key+'"]').focus({preventScroll:true});
      });
      const orb=host.querySelector('.orb'),info=host.querySelector('.orb-info'),needle=host.querySelector('#needle');
      let idx=length-1;
      function show(i){
        if(i===null){
          info.innerHTML='<small>训练天数</small><b>'+count+'</b><span>共 '+length+' 天</span>';needle.innerHTML='';return;
        }
        idx=Math.max(0,Math.min(length-1,i));
        const date=shift(start,idx),n=daily[idx].length;
        orb.setAttribute('aria-valuenow',idx+1);orb.setAttribute('aria-valuetext',date+' '+n+' 次');
        info.innerHTML='<small>'+date+'</small><b class="orb-min">'+(n?number(sum(daily[idx],'duration_min')):'—')+'</b><span>'+(n?'分钟 · '+n+' 次':'无活动记录')+'</span>';
        needle.innerHTML='<path d="M'+point(idx,78)+'L'+point(idx,148)+'"/>';
      }
      function locate(e){
        const b=orb.getBoundingClientRect(),x=e.clientX-b.x-b.width/2,y=e.clientY-b.y-b.height/2;
        if(Math.hypot(x,y)<b.width*.22)return null;
        return (Math.round(Math.atan2(x,-y)*length/(Math.PI*2))+length)%length;
      }
      function go(i){
        if(i===null)return s.route('calendar');
        const rows=daily[i];
        if(rows.length===1)s.route('analysis',rows[0].id);
        else if(rows.length){
          s.modal(shift(start,i),rows.map(session).join(''));
          el('dialogBody').querySelectorAll('[data-session]').forEach(b=>b.onclick=()=>{el('dialog').close();s.route('analysis',b.dataset.session)});
        }else s.route(focus?'calendar':'health',shift(start,i));
      }
      orb.onpointermove=e=>show(locate(e));orb.onpointerleave=()=>show(null);
      orb.onkeydown=e=>{
        if(e.key==='Enter')go(idx);
        if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();show(idx+(e.key==='ArrowRight'?1:-1))}
      };
      orb.onclick=e=>go(locate(e));show(null);
    }
    picker.onchange=update;update();
  }
  const bodyMetrics={
    sleep_minutes:['睡眠时长','小时','#b6a3ff','moon'],resting_hr:['静息心率','bpm','#ff9895','heart'],
    last_night_avg_ms:['夜间 HRV','ms','#60b8ff','wave'],body_battery:['身体电量','分','#5af1b8','load'],
    steps:['步数','步','#62dddb','running'],average_stress:['平均压力','分','#ffc474','wave'],
    weight_kg:['体重','kg','#bbadff','load'],min_hr:['最低心率','bpm','#f09093','heart'],
    max_hr:['最高心率','bpm','#ffaaa2','heart'],weekly_avg_ms:['设备周均 HRV','ms','#78bdff','wave'],
    hrv:['未标时段 HRV','ms','#97acc8','wave'],max_stress:['最高压力','分','#ffc474','wave']
  };
  function measured(k,v){return !finite(v)?'—':k==='sleep_minutes'?number(v/60,2):number(v,2)}
  function series(points,c,small=false){
    const valid=points.filter(finite);
    if(!valid.length)return '<div class="st-blank">暂无可展示的观测值</div>';
    const lo=Math.min(...valid),hi=Math.max(...valid),w=small?150:960,h=small?40:202;
    let line='',dots='',gap=true,prev,prior;
    points.forEach((v,i)=>{
      if(!finite(v)){gap=true;return}
      const x=(i/Math.max(1,points.length-1)*(w-10)+5).toFixed(2);
      const y=((1-(hi===lo ? 0.5 : (v-lo)/(hi-lo)))*(h-16)+8).toFixed(2);
      line+=(gap?'M':'L')+x+' '+y;
      if(gap||!finite(points[i+1])||points.length<=35)dots+='<circle cx="'+x+'" cy="'+y+'" r="'+(small?1.9:3)+'"/>';
      gap=false;prev=x;prior=y;
    });
    return `<svg class="st-spark" style="color:${c}" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">
    <path d="${line}" stroke="currentColor" stroke-width="${small?1.7:2.1}" vector-effect="non-scaling-stroke"/>
    <g fill="currentColor" stroke="none">${dots}<circle cx="${prev}" cy="${prior}" r="${small?2.6:4}"/></g></svg>`;
  }
  function tiles(root,h,d){
    root.innerHTML=['sleep_minutes','resting_hr','last_night_avg_ms','body_battery'].map(k=>{
      const [name,unit,color,glyph]=bodyMetrics[k],r=h.days.find(r=>finite(r.values[k])&&!r.flagged[k]);
      const rows=new Map(h.days.filter(i=>i.source===r?.source&&!i.flagged[k]).map(i=>[i.day,i.values[k]]));
      const vals=Array.from({length:14},(_,i)=>rows.get(shift(d.date,i-13)));
      return `<button class="panel st-tile" data-view="${k}" style="--tint:${color}">
        <span class="label">${icon(glyph)}${name}</span>
        <strong>${measured(k,r?.values[k])} <small>${unit}</small></strong>
        <div class="st-mini">${series(vals,color,true)}</div>
        <small>${r?(r.day===d.date?'今天':'最近记录 '+r.day):'暂无观测'} · 近 14 天</small>
      </button>`;
    }).join('');
  }
  async function findRecentRoute(runs,s){
    s.modal('同路线复盘','<div class="stack"><p id="routeSearch" role="status"></p><small>在本机按日期查找最近一次有历史路线可对照的跑步。首次打开需要解析轨迹，关闭此窗口可停止继续查找。</small></div>');
    const status=el('routeSearch');
    const active=()=>status.isConnected&&el('dialog').open;
    try{
      for(const [i,run] of runs.entries()){
        status.textContent='正在对照 '+run.date+' 的跑步 · '+(i+1)+' / '+runs.length;
        const result=await s.api('route-peers?id='+encodeURIComponent(run.id));
        if(!active())return;
        if(result.status==='matched'){
          el('dialog').close();
          s.route('analysis',run.id,{review:true,initialMatches:result});
          return;
        }
      }
      status.textContent='最近 '+runs.length+' 次候选跑步中没有找到可对照的路线。你仍可在任意一次跑步详情中单独查找。';
    }catch{
      if(active())status.textContent='暂时无法比对本机轨迹，请刷新后重试。';
    }
  }
  // Decorative landscape only. No location or performance is inferred from the illustration.
  function horizon(runner){
    let seed=7427;
    function rand(){seed=seed*16807%2147483647;return seed/2147483647}
    function ridge(nodes,fill,jag=1,end='L902 350H0Z'){
      let path='';
      for(let i=1;i<nodes.length;i++){
        const [a,b]=nodes[i-1],[x,y]=nodes[i];
        for(let k=a;k<x;k+=2){
          const h=b+(y-b)*(k-a)/(x-a)+jag*(Math.sin(k*.23)*.45+rand()-.5);
          path+=(path?'L':'M')+k+' '+h.toFixed(1);
        }
      }
      return '<path fill="'+fill+'" d="'+path+end+'"/>';
    }
    function pines(n,start,span,y,height,color){
      let trees='';
      for(let i=0;i<n;i++){
        const x=start+rand()*span,h=(.24+rand()*.85)*height;
        trees+='<use href="#tmFir" transform="translate('+x.toFixed(1)+' '+y(x).toFixed(1)+') scale('+(h/100).toFixed(3)+')"/>';
      }
      return '<g fill="'+color+'">'+trees+'</g>';
    }
    const water=Array.from({length:90},(_,i)=>{
      const x=(rand()-.5)*235,y=187+rand()*73;
      return '<path stroke="#fff9c3" stroke-width="'+(.2+rand())+'" opacity="'+(.55*Math.exp(-Math.abs(x)/42))+'" d="M'+(646+x).toFixed(1)+' '+y.toFixed(1)+'h'+(3+rand()*26).toFixed(1)+'"/>';
    }).join('');
    const skyline=Array.from({length:46},(_,i)=>{
      const x=rand()*810,y=rand()*122;
      return '<circle cx="'+x.toFixed(1)+'" cy="'+y.toFixed(1)+'" r="'+(rand()*.9).toFixed(2)+'" opacity=".6"/>';
    }).join('');
    return `<svg class="tm-scene" aria-hidden="true" viewBox="0 0 900 340" preserveAspectRatio="xMaxYMid slice" xmlns="http://www.w3.org/2000/svg">
    <defs>
      <linearGradient id="tmSky" x2="0" y2="1"><stop stop-color="#124353"/><stop offset=".28" stop-color="#68aca4"/><stop offset=".53" stop-color="#f0d19b"/><stop offset="1" stop-color="#20727a"/></linearGradient>
      <radialGradient id="tmLight"><stop stop-color="#ffdd90"/><stop offset=".34" stop-color="#ffcc88" stop-opacity=".62"/><stop offset="1" stop-color="#ffbe7e" stop-opacity="0"/></radialGradient>
      <linearGradient id="tmLake" x2="0" y2="1"><stop stop-color="#f9dea2"/><stop offset=".27" stop-color="#88b0a1"/><stop offset="1" stop-color="#226677"/></linearGradient>
      <linearGradient id="tmShade"><stop stop-color="#09232c"/><stop offset=".24" stop-color="#0a242d" stop-opacity=".93"/><stop offset=".57" stop-color="#0b252c" stop-opacity="0"/></linearGradient>
      <linearGradient id="tmHaze" x2="0" y2="1"><stop stop-color="#185463"/><stop offset="1" stop-color="#5f9997"/></linearGradient>
      <path id="tmFir" d="M0 1h-2l1-20-15 4 8-9-12 4 11-10-6 1 8-9-10 3 9-10-5 1 7-10-7 2 8-12-4 2 5-12-3 2 5-12 2-16 3 17 5 12-4-2 6 13-5-3 9 14-7-2 9 12-6-1 8 10-9-2 10 12-6-2 8 10-12-3 7 8-14-3 1 19Z"/>
      <filter id="tmGrain"><feTurbulence type="fractalNoise" baseFrequency=".67" numOctaves="2" stitchTiles="stitch"/></filter>
    </defs>
    <g stroke="none">
      <path fill="url(#tmSky)" d="M0 0H900V340H0Z"/>
      <ellipse cx="645" cy="141" rx="293" ry="192" fill="url(#tmLight)"/>
      <g fill="#fffde5">${skyline}<circle cx="644" cy="114" r="46"/></g>
      <g fill="#ffebc0" opacity=".37">
        <path d="M410 76l111-6 21 2 44 2-63 1zm55-7 54-5 37 3-49 2zm196 24 38-6 19 2 35-4 69 6-114 2zM545 118l46-4 28 3-15 1zm84-45 88-3 13 3zm-28 58 105-5 51 5z"/>
      </g>
      ${ridge([[0,79],[262,84],[353,50],[388,71],[417,67],[447,91],[476,88],[550,119],[576,109],[591,117],[614,115],[646,139],[702,116],[725,117],[748,100],[772,108],[800,95],[901,102]],'#adaca0',3)}
      ${ridge([[0,78],[387,115],[457,108],[529,135],[550,134],[584,146],[632,155],[680,139],[697,142],[728,125],[739,126],[784,95],[802,98],[848,55],[866,77],[902,62]],'#719699',3)}
      <path fill="#efd2a2" opacity=".48" d="M846 56l-44 44 24-13-7 12 19-17-1 11 10-19 6 4zM783 97l-34 25 31-16 2 4 5-8 10 1z"/>
      ${ridge([[0,90],[250,96],[356,65],[410,101],[445,104],[487,135],[515,141],[549,154],[610,169],[648,162],[705,155],[733,143],[766,146],[811,115],[836,112],[901,92]],'#467e83',3)}
      <path d="M410 176Q674 183 900 166V340H410Z" fill="url(#tmLake)"/>
      ${water}
      ${ridge([[0,60],[343,125],[388,120],[431,139],[453,146],[509,157],[596,185]],'url(#tmHaze)',2,'L521 202L0 350Z')}
      <path d="M900 84l-36 17-24 21-53 14-21 18-41 20-53 12 228 4zm0 61-83 18-39 23-64 9 186 7z" fill="#2b6267"/>
      ${pines(125,728,177,x=>183-(x-728)*.38,12,'#295e63')}
      <path d="M900 125l-171 57-43 7 214 6Z" fill="#285e62"/>
      <path d="M900 155l-83 22-57 28-39 9 179 5Z" fill="#153f49"/>
      ${pines(125,760,157,x=>211-(x-760)*.39,24,'#153f49')}
      <path d="M900 191l-61 9-36 28-101 28-83 46 281 43Z" fill="#0c303a"/>
      ${pines(100,736,185,x=>264-(x-736)*.44,48,'#0c303a')}
      ${pines(62,812,101,x=>293-(x-815)*.88,99,'#09242c')}
      <use href="#tmFir" transform="translate(879 267) scale(1.85)" fill="#08222b"/>
      ${pines(115,305,191,x=>131+(x-292)*.47,45,'#103942')}
      <path fill="#103942" d="M0 84l323 46 198 98 118 51v66H0Z"/>
      ${pines(52,261,176,x=>172+(x-260)*.36,104,'#0d2a32')}
      <path fill="#0b2630" d="M0 119l342 63 55 29 75 17 66 4 77-1 34 14 18 17 35 14 37 17 71-32 90-36v119H0Z"/>
      <path fill="#284746" d="M410 253l123-21 50-1 27-4 31 14-43-5-37 1 40 6-82 1-56 16zm254 9 76 37 62-36-37 36 63-22-54 38z"/>
      <path fill="#d3a977" d="M408 266l129-32 40-5 35-2 40 18-39-13-25-1-54 8-85 27zm146-24 19-4 31 5-14 2z"/>
      ${runner?`<g transform="translate(566 160) scale(.88)">
        <g fill="#081b22"><path d="M37 10l-3 9 8 4 4-11Z"/><path d="M37 1q9-4 12 3l1 4 2 3-2 1-2 5-8-2-6-6Z"/>
        <path d="M33 7l2-6 11-2 6 3 7 2-11 1-9 5Z"/>
        <path d="M24 38l14 3 10 8 11 3 3 6-10 12-3 5 4 4-4 1-8-6 12-16-22-4-13-6Z"/>
        <path d="M20 43l13 5-17 14-7-1-16-5-6 4-3-2 7-11 2 1v4l18 2Z"/>
        <path d="M40 20l7 7 11-5 3-4 4 2-3 7-15 10-12-9ZM28 16 16 19 8 33 3 38l3 3 7-5 7-10 12-1Z"/></g>
        <path fill="#fb8051" d="M29 16l10-1 6 6-4 8-4 11 2 4-8 1-12-5 8-15-5-2Z"/>
        <path fill="#9d3c2c" d="M26 26l8-8-1 10 4 5-8 6 4 5-14-4Z"/>
        <path fill="#ffe2a3" d="M30 16l11-1 6 8-4 2-3-8ZM5 53l8 1 8-7-6 9zM50 51l10 1 2 6-4-4z"/>
      </g>`:''}
      <g fill="none" stroke="#163637" stroke-width="1.6"><path d="M524 77q6-2 10 3 2-6 9-7m-1-9q5 0 8 3 2-5 7-5m-43 1q5-1 7 2 0-3 5-5"/></g>
      <path fill="#fff" filter="url(#tmGrain)" opacity=".075" d="M0 0H900V340H0Z"/>
      <path fill="url(#tmShade)" d="M0 0H900V340H0Z"/>
    </g></svg>`;
  }
  const dayPart=day=>Number(day.slice(5,7))+' 月 '+Number(day.slice(8))+' 日';
  function scene(d){
    const r=d.activities[0],today=r?.date===d.date,plans=d.plans.filter(p=>p.status==='approved');
    const caution=['high','moderate'].includes(d.today.risk);
    const map=today&&r.sport==='running'&&r.sources?.some(k=>k==='garmin-cn'||k==='garmin-global')&&
      !['indoor_running','treadmill_running','virtual_run'].includes(r.sport_type);
    if(caution)return {mode:'caution',title:d.today.risk==='high'?'先留意身体信号':'今天，先关注恢复',
      text:d.today.actions.join(' ')||'请先查看今天的身体状态和已记录的提示。',job:'get_today_report',label:'查看身体提示',today};
    if(today)return {mode:'after',title:r.name||'今天的'+r.sport_label,map,today,plans};
    const check=d.today.check_in,plan=plans[0];
    const planned=plan?symbols[plan.sport][0]+(finite(plan.duration_min)?' '+mins(plan.duration_min):''):'';
    const last=r?(age(d.date,r.date)===1?'昨天':dayPart(r.date))+'的'+r.sport_label:'';
    return {mode:'before',today,plans,
      title:plan?'今日课表 · '+planned:check?'今天打算怎么练？':'今天感觉怎么样？',
      text:check?(d.today.actions.join(' ')||'今天的体感已记录。结合已有记录和课表，看看接下来的安排。'):
        (plan?'训练前先记录疲劳、睡眠和疼痛情况，再核对今天的安排。':
          last?'上次训练是 '+last+'。先记体感，再看安排。':'记录身体感受，看看今天的训练选择。'),
      job:check?'preview_training_decision':'preview_check_in',
      label:check?'查看训练选择':'记录今日体感'};
  }

  function quickFacts(r){
    const time=finite(r.duration_min)?Math.round(r.duration_min*60):null;
    const duration=time!==null?[Math.floor(time/3600)||null,Math.floor(time/60)%60,time%60]
      .filter(n=>n!==null).map(n=>String(n).padStart(2,'0')).join(':'):null;
    const facts=[
      finite(r.distance_m)&&r.distance_m>0?(r.sport==='swimming'?['距离',number(r.distance_m),'m']:['距离',number(r.distance_m/1000,2),'km']):null,
      duration?['用时',duration,'']:null,
      finite(r.pace_min_per_km)?['平均配速',pace(r.pace_min_per_km),'/km']:
        finite(r.pace_min_per_100m)?['平均配速',pace(r.pace_min_per_100m),'/100m']:
        finite(r.speed_km_per_hour)?['平均速度',number(r.speed_km_per_hour,1),'km/h']:null,
      finite(r.avg_hr)?['平均心率',number(r.avg_hr),'bpm']:null
    ].filter(Boolean);
    return facts.length?'<div class="tm-facts">'+facts.map(([name,val,unit])=>
      '<div><small>'+name+'</small><strong>'+val+' <em>'+unit+'</em></strong></div>').join('')+'</div>':'';
  }

  function workoutWeek(d){
    const {current,delta}=Journey.compareWeek(d.activities,d.date);
    const days=Array.from({length:7},(_,i)=>{
      const day=shift(d.date,i-6),rows=current.rows.filter(r=>r.date===day);
      return {day,rows,time:sum(rows,'duration_min')};
    });
    const peak=Math.max(1,...days.map(d=>d.time||0));
    const bars=days.map(({day,rows,time},i)=>{
      const label=day+' · '+(rows.length?rows.map(r=>r.sport_label+' '+mins(r.duration_min)).join('、'):'无训练记录');
      const link=rows.length===1?'data-session="'+esc(rows[0].id)+'"':'data-jump="calendar" data-day="'+day+'"';
      const parts=rows.filter(r=>finite(r.duration_min)&&r.duration_min>0).map(r=>
        '<i style="background:'+symbols[r.sport][2]+';flex:'+r.duration_min+'"></i>').join('');
      return `<button ${link} title="${esc(label)}" aria-label="${esc(label)}">
        <span class="tm-stick"><span style="height:${time?Math.max(6,Math.round(100*time/peak)):0}%">${parts}</span></span>
        <small>${i===6?'今天':stamp(day).slice(-2)}</small></button>`;
    }).join('');
    const diff=delta===null?'':delta===0?'与前 7 天持平':'比前 7 天'+(delta>0?'多 ':'少 ')+Math.abs(delta)+' 分';
    const legend=Object.entries(symbols).filter(([k])=>current.rows.some(r=>r.sport===k))
      .map(([, [label,,c]])=>'<span style="--ink:'+c+'">'+label+'</span>').join('');
    return `<section class="panel tm-week">
      ${head('近 7 天','<button class="link" id="joRecap">对比前 7 天 '+icon('chevron')+'</button>')}
      <div class="tm-weekdata"><b>${current.minutes!==null?(current.missing?'已知 ':'')+mins(current.minutes):'暂无时长'}</b>
        <span>${current.days} 个训练日</span>${diff?'<small>'+diff+'</small>':''}</div>
      <div class="tm-bars">${bars}</div><div class="tm-legend">${legend}${nav('查看年轮与趋势','trends')}</div>
    </section>`;
  }
  function signals(host,h,d){
    const keys=['sleep_minutes','resting_hr','last_night_avg_ms','body_battery','steps','average_stress','weight_kg'];
    const values=[];
    for(const k of keys){
      const r=h.days.find(r=>finite(r.values[k])&&!r.flagged[k]&&r.day<=d.date);
      if(!r||age(d.date,r.day)>6)continue;
      const [name,unit,c,glyph]=bodyMetrics[k];
      const rows=new Map(h.days.filter(i=>i.source===r.source&&!i.flagged[k]).map(i=>[i.day,i.values[k]]));
      const pts=Array.from({length:14},(_,i)=>rows.get(shift(d.date,i-13)));
      values.push({day:r.day,markup:`<button data-view="${k}" style="--ink:${c}">
        <span>${icon(glyph)}${name}${r.day===d.date?'':'<small>'+dayPart(r.day)+'</small>'}</span>
        <b>${k==='sleep_minutes'?mins(r.values[k]):measured(k,r.values[k])+' <small>'+unit+'</small>'}</b>
        <span class="tm-spark" aria-hidden="true">${pts.filter(finite).length>=2?series(pts,c,true):''}</span>
        ${icon('chevron')}</button>`});
    }
    host.innerHTML=values.sort((a,b)=>b.day.localeCompare(a.day)).slice(0,3).map(i=>i.markup).join('')||
      '<div class="tm-no-metrics"><p>最近 7 天还没有身体数据。连接手表后，可以在这里查看睡眠和心率。</p>'+nav('查看设备与同步','devices','link')+'</div>';
  }
  function trends(root,d,s){
    root.innerHTML=title('训练年轮与趋势','按运动项目和日期回顾')+`
      <div class="tm-trends"><section class="panel st-hero-main">
      ${head('训练年轮','<select id="season" aria-label="训练年轮统计范围"><option value="d365">近 365 天</option><option value="d90">近 90 天</option><option value="d28">近 28 天</option></select>')}
      <div id="seasonCard"></div></section><section id="chart" class="panel"></section></div>`;
    dial(el('seasonCard'),d,s);s.trendChart();
  }
  function home(root,d,s){
    const t=d.today,r=d.activities[0],current=d.activities.filter(row=>row.date===d.date);
    if(!r&&!d.plans.length){
      Journey.empty(root,d,s);
      const tilesHost=el('stTiles'),healthIntro=el('joEarlyHealth');
      if(t.risk==='high'||t.risk==='moderate'||d.sync.status==='failed'){
        root.querySelector('.jo-empty').insertAdjacentHTML('beforebegin',Journey.focus(d));
      }
      fetchOnce(s,'wellness').then(h=>{
        if(!tilesHost?.isConnected||!h.days.length)return;
        healthIntro.hidden=false;tiles(tilesHost,h,d);
      }).catch(()=>{if(tilesHost?.isConnected){healthIntro.hidden=false;tilesHost.textContent='身体数据读取未完成，请刷新。'}});
      return;
    }
    const view=scene(d),after=view.mode==='after',warn=view.mode==='caution';
    const hour=Number(new Intl.DateTimeFormat('en-GB',{timeZone:d.timezone,hour:'2-digit',hourCycle:'h23'}).format(new Date()));
    const hello=hour<5?'夜深了':hour<11?'早上好':hour<14?'中午好':hour<18?'下午好':'晚上好';
    const runs=d.activities.filter(a=>a.sport==='running'&&a.distance_m>=800&&
      a.sources?.some(k=>k==='garmin-cn'||k==='garmin-global')&&!['treadmill_running','virtual_run','indoor_running'].includes(a.sport_type)).slice(0,12);
    const prompt=after&&view.plans.length?emit('核对课表','list_plan_execution','outline'):
      after?'<button class="outline" data-job="preview_training_memory" data-kind="body_status">记练后感受</button>':
      warn?nav('查看身体数据','health','outline'):
      view.plans.length?nav('看完整课表','progress','outline'):r?'<button data-session="'+esc(r.id)+'" class="outline">上次训练</button>':'';
    const primary=after?'<button class="primary" data-session="'+esc(r.id)+'">查看训练复盘 '+icon('chevron')+'</button>':emit(view.label+' '+icon('chevron'),view.job,'primary');
    const eyebrow=after?icon(symbols[r.sport][1])+'今天 '+esc(r.time)+' · '+esc(r.sport_label)+(current.length>1?' · 第 '+current.length+' 次训练':''):
      warn?icon('heart')+'身体提醒':icon('wave')+(t.check_in?'已记录今日体感':'训练前');
    const map=view.map?'<button id="quickMap" class="tm-map"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6l6-3 6 3 6-3v15l-6 3-6-3-6 3zm6-3v15m6-12v15"/></svg>看本次足迹 '+icon('chevron')+'</button>':'';
    const issue=d.sync.status==='failed'?'<div class="tm-offline">上次同步未完成，以下是本机已有记录。'+nav('检查设备','devices')+'</div>':'';
    root.innerHTML=`<div class="tm-greet row">
        <div><h1>${hello}<span id="tmName"></span></h1><small>${dayPart(d.date)} · ${stamp(d.date).slice(-2)}</small></div>
        <button class="outline" data-job="preview_training_memory" data-kind="activity"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v16M4 12h16"/></svg>记录训练</button>
      </div>${issue}
      <section class="tm-feature tm-${view.mode}">
        ${horizon(after&&r.sport==='running')}
        <div class="tm-copy"><span class="tm-kicker">${eyebrow}</span>
        <h2 title="${esc(view.title)}">${esc(view.title)}</h2>
        ${after?quickFacts(r):'<p>'+esc(view.text)+'</p>'}
        <div class="st-actions">${primary}${prompt}</div></div>${map}
      </section>
      <div class="tm-pair">${workoutWeek(d)}
        <section class="panel tm-health">${head('身体状态',nav('查看趋势 '+icon('chevron'),'health'))}
          <div id="tmSignals"></div>
          <div class="tm-check row"><span>${t.check_in?'今天已记录体感':'今天感觉怎么样？'}</span>${emit(t.check_in?'回看体感':'记录体感',t.check_in?'get_recent_check_ins':'preview_check_in')}</div>
        </section></div>
      <section class="panel tm-latest">${head('最近训练',nav('全部记录 '+icon('chevron'),'analysis'))}
      ${d.activities.slice(0,3).map(session).join('')||'<p class="muted">暂无记录</p>'}</section>
      <div class="tm-extra">
      ${runs.length>1?'<button class="link" id="quickReview">同路线复盘</button>':''}
      <button class="link" id="coach">${icon('star')}DeepSeek 解读</button></div>`;
    const name=el('tmName');
    s.personal.then(p=>{if(name.isConnected&&p.profile.display_name)name.textContent='，'+p.profile.display_name}).catch(()=>{});
    el('joRecap').onclick=Journey.recap;
    el('coach').onclick=()=>s.ask('');
    if(el('quickReview'))el('quickReview').onclick=()=>findRecentRoute(runs,s);
    if(el('quickMap'))el('quickMap').onclick=()=>s.route('explore',r.id,{mode:'fog'});
    const host=el('tmSignals');
    fetchOnce(s,'wellness').then(h=>{if(host.isConnected)signals(host,h,d)}).catch(()=>{
      if(host.isConnected)host.textContent='暂时无法读取身体数据，请刷新。';
    });
  }
  const originName={'daily-summary':'每日摘要','steps':'步数记录','body-battery':'身体电量','heart-rate':'心率','sleep':'夜间睡眠','hrv':'HRV','stress':'压力','body-weight':'体重'};
  const contextLabels={mood:'心情',illness:'身体不适',pain:'疼痛',soreness:'酸痛',work_stress:'工作压力',motivation:'意愿',fatigue:'疲劳',travel:'出行',alcohol:'饮酒',rpe:'用力程度',note:'备注',avg_hr:'平均心率',avg_power_w:'平均功率',distance_m:'距离（米）',duration_min:'时长（分钟）',sport:'运动项目',sleep_hours:'睡眠时长',stress:'压力',pain_area:'疼痛部位'};
  function noteValues(obj){
    return Object.entries(obj).map(([k,v])=>k==='note'?'<p class="st-note">'+esc(v)+'</p>':
      '<span class="st-tag">'+esc(contextLabels[k]||k)+' '+(typeof v==='boolean'?flag(v):k==='sport'?esc(symbols[v]?.[0]||v):esc(v))+'</span>').join('');
  }
  function health(root,d,s,h,id){
    const requested=Object.hasOwn(bodyMetrics,id);
    let key=requested?id:'sleep_minutes';
    const isDay=/^\d{4}-\d{2}-\d{2}$/.test(id);
    const sources=[...new Set(h.days.map(r=>r.source))];
    let source=h.days.find(r=>isDay?r.day===id:finite(r.values[key]))?.source||sources[0];
    let selected=isDay?id:null,span=isDay?0:90;
    function firstMetric(){
      return Object.keys(bodyMetrics).find(k=>h.days.some(r=>r.source===source&&finite(r.values[k])&&!r.flagged[k]));
    }
    if(!requested)key=firstMetric()||key;
    if(s.state.vitals){
      const saved=s.state.vitals;
      key=saved.key;span=saved.span;selected=saved.selected;
      if(sources.includes(saved.source))source=saved.source;
    }
    let notes=[];
    function dailyNotes(){
      const box=root.querySelector('.jo-daily-notes');
      if(!box)return;
      const entries=notes.filter(o=>o.occurred_at?.slice(0,10)===selected);
      box.hidden=!entries.length;
      box.innerHTML='<h3>当天的身体状态笔记</h3>'+entries.map(o=>
        '<article><small>'+when(o.occurred_at)+'</small>'+noteValues(o.fields)+'</article>').join('');
    }
    fetchOnce(s,'personal').then(p=>{
      notes=p.memory.filter(o=>o.kind==='body_status');
      if(root.isConnected)dailyNotes();
    }).catch(()=>{});
    root.innerHTML=title('身体数据','',emit('记录体感','preview_check_in','outline'))+`
      ${sources.length?'':'<section class="panel st-source-start"><h2>想看睡眠和心率？</h2><p>连接设备并同步后，这里会显示每天的变化。也可以先记下自己的感受。</p>'+nav('查看设备与同步','devices','outline')+'</section>'}
      <section class="panel st-health" ${sources.length?'':'hidden'}><div class="row st-filter">
        <select aria-label="数据来源" id="measureSource"></select>
        <div class="switch">${[28,90,365,0].map(i=>'<button data-hspan="'+i+'">'+(i?i+' 天':'全部')+'</button>').join('')}</div></div>
        <div id="measureTabs"></div><div id="measurePlot"></div>
      </section>
      <div id="dayPanel" class="panel"></div>
      <section class="panel st-check">${head('体感签到',emit('最近签到 ›','get_recent_check_ins'))}
      ${h.checkins.map(i=>'<article><small>'+when(i.at)+'</small><div>'+noteValues(i.values)+'</div></article>').join('')||'<p class="muted">还没有体感签到，准备度仍为未知。</p>'}</section>`;
    const picker=el('measureSource');
    for(const src of sources)picker.add(new Option(sourceNames[src]||src,src));
    if(!sources.length){picker.add(new Option('暂无设备记录',''));picker.disabled=true}
    else picker.value=source;
    function chart(){
      const records=h.days.filter(r=>r.source===source),byDay=new Map(records.map(r=>[r.day,r]));
      const first=[records.at(-1)?.day,selected,d.start_date,d.date].filter(Boolean).sort()[0]||d.date;
      const end=d.date;
      const start=span?shift(end,1-span):first;
      const n=age(end,start)+1;
      const list=Array.from({length:n},(_,i)=>shift(start,i));
      const points=list.map(day=>byDay.get(day));
      const latest=records.find(r=>r.day>=start&&finite(r.values[key])&&!r.flagged[key]);
      if(!selected||selected<start||selected>end)selected=latest?.day||end;
      const [label,unit,col]=bodyMetrics[key];
      root.querySelectorAll('[data-hspan]').forEach(b=>{
        b.setAttribute('aria-pressed',String(Number(b.dataset.hspan)===span));
        b.onclick=()=>{span=Number(b.dataset.hspan);selected=null;chart()};
      });
      el('measureTabs').innerHTML=Object.entries(bodyMetrics).filter(([k])=>k===key||records.some(r=>finite(r.values[k])))
        .map(([k,[name]])=>'<button data-metric="'+k+'" aria-pressed="'+(key===k)+'">'+name+'</button>').join('');
      el('measureTabs').querySelectorAll('button').forEach(b=>b.onclick=()=>{key=b.dataset.metric;selected=null;chart()});
      const values=points.map(r=>r?.flagged[key]?null:r?.values[key]);
      const ok=values.filter(finite);
      const mean=ok.length?ok.reduce((a,b)=>a+b,0)/ok.length:null;
      const captions={hrv:'旧记录未标注测量时段，单独查看，不用于夜间 HRV 比较。',weekly_avg_ms:'设备提供的周平均值，按记录日期展示。',body_battery:'显示设备记录的身体电量数值。',sleep_minutes:'按睡眠归属日统计。独立睡眠记录优先于每日摘要。'};
      el('measurePlot').innerHTML=`<div class="st-detail-grid" style="--tint:${col}">
        ${metric(label+' · '+(latest?.day||'暂无'),measured(key,latest?.values[key]),unit)}
        ${metric('时段均值',measured(key,mean),unit)}
        ${metric('有记录',ok.length,'/ '+n+' 天')}
        ${metric('最低 — 最高',ok.length?measured(key,Math.min(...ok))+' — '+measured(key,Math.max(...ok)):'—')}
      </div>
      <div class="st-timeline" style="--tint:${col}">
        ${series(values,col)}
        <span class="st-cursor"></span>
        <input id="scrubDay" type="range" min="0" max="${n-1}" aria-label="选择身体数据日期">
      </div>
      <div class="st-axes">${[0,.25,.5,.75,1].map(f=>'<small>'+list[Math.round((n-1)*f)]+'</small>').join('')}</div>
      <p class="note">${captions[key]||''}拖动查看当天训练。缺失或带质量提示的读数不计入曲线和均值。</p>`;
      const range=el('scrubDay');
      function detail(){
        s.state.vitals={key,source,selected,span};
        const i=age(selected,start);
        range.value=String(i);
        const r=byDay.get(selected);
        const activity=d.activities.filter(a=>a.date===selected);
        range.setAttribute('aria-valuetext',selected+' '+measured(key,r?.values[key]));
        const cursor=root.querySelector('.st-cursor');
        cursor.style.left=(100*i/Math.max(1,n-1))+'%';
        cursor.dataset.caption=measured(key,r?.values[key])+' '+unit;
        cursor.classList.toggle('st-right',i>(n-1)/2);
        const seen=Object.keys(bodyMetrics).filter(k=>finite(r?.values[k]));
        el('dayPanel').innerHTML=`<div class="row st-section"><h2>当日记录</h2><div class="st-actions">
        <button class="outline" aria-label="前一天" id="dayBefore" ${selected===start?'disabled':''}>‹</button>
        <input id="healthDate" aria-label="按日期查找" type="date" min="${start}" max="${end}" value="${selected}">
        <button class="outline" aria-label="后一天" id="dayAfter" ${selected===end?'disabled':''}>›</button></div></div>
        <div class="st-detail-grid st-reads">${seen.map(k=>metric(bodyMetrics[k][0],measured(k,r.values[k]),bodyMetrics[k][1],
          (originName[r.origin[k]]||'其他记录')+(r.flagged[k]?' · 质量提示':''))).join('')||'<p class="muted">这一天没有该来源的身体数据。</p>'}</div>
        ${r?.observations?.length?'<details class="st-provenance"><summary>查看当日来源记录 · '+r.observations.length+' 条</summary>'+r.observations.map(o=>line(esc(originName[o.kind]||o.kind)+(o.flagged?' · 质量提示':''),Object.entries(o.values).map(([k,v])=>bodyMetrics[k][0]+' '+measured(k,v)+' '+bodyMetrics[k][1]).join('、')||'当天无有效读数')).join('')+'</details>':''}
        <div class="jo-daily-notes" hidden></div>
        ${activity.map(session).join('')||'<p class="muted">这一天没有运动记录。</p>'}
        <div class="row">${emit('查看这一天的日报','get_today_report')}${nav('查看训练日历 ›','calendar')}</div>`;
        dailyNotes();
        el('dayPanel').querySelector('[data-job]').dataset.date=selected;
        el('dayPanel').querySelector('[data-jump]').dataset.day=selected;
        el('dayBefore').onclick=()=>{selected=shift(selected,-1);detail()};
        el('dayAfter').onclick=()=>{selected=shift(selected,1);detail()};
        el('healthDate').onchange=e=>{if(list.includes(e.target.value)){selected=e.target.value;detail()}};
      }
      range.oninput=()=>{selected=list[range.valueAsNumber];detail()};
      detail();
    }
    picker.onchange=()=>{
      source=picker.value;selected=null;
      if(!h.days.some(r=>r.source===source&&finite(r.values[key])))key=firstMetric()||key;
      chart();
    };
    chart();
  }
  function preferences(v){
    return [
      ['重点项目',symbols[v.focus_sport]?.[0]],
      ['关键课安排',{focus_blocks:'分阶段聚焦',mixed:'混合安排'}[v.key_session_pattern]],
      ['穿插其他项目有氧课',v.aerobic_mixing===true?'允许':v.aerobic_mixing===false?'不穿插':null],
      ['质量课首选日',weekdays[v.preferred_quality_weekday]],
      ['长课首选日',weekdays[v.preferred_long_weekday]]
    ].map(([k,val])=>line(k,val||'<small>未设置</small>')).join('');
  }
  function profile(root,p){
    const me=p.profile,g=p.growth,pre=p.preferences,events=p.memory;
    const kinds={preference:'偏好笔记',goal_note:'目标想法',activity:'训练笔记',body_status:'身体状态'};
    const calibration={current:'在有效期内',missing:'待校准',stale:'已过期',unverified:'待核实'};
    root.innerHTML=title('档案与偏好','')+`
      <div class="panel st-profile">
        <div class="st-person"><b>${esc((me.display_name||'T').slice(0,1))}</b><div><h2>${esc(me.display_name)}</h2>
        <small>${esc(me.timezone)} · ${me.units==='metric'?'公制':me.units==='statute'?'英制':esc(me.units)} · ${when(me.created_at).slice(0,10)} 建档</small></div></div>
        ${metric('最早记录',esc(p.first||'—'))}${metric('有效记录',number(p.total),'条')}${metric('训练笔记',events.length,'条')}
      </div>
      <div class="st-grid"><section class="panel">
        ${head('排课偏好',emit('编辑偏好 ›','preview_training_preferences'))}
        <p class="note">${pre.source==='user_confirmed'?'本人确认于 '+when(pre.confirmed_at):'尚未保存个人排课设置'}。制定计划时可使用这些偏好。</p>
        ${pre.source==='user_confirmed'?preferences(pre.preferences):'<p class="muted">选出能训练的日子、每次能留出的时间，以及更喜欢在哪天完成长课。</p><details><summary>查看当前设置</summary>'+preferences(pre.preferences)+'</details>'}
        ${p.preference_history.length>1?'<details><summary>历次确认</summary>'+p.preference_history.map(x=>'<small>'+when(x.confirmed_at)+(x.current?' · 当前':'')+'</small>'+preferences(x.preferences)).join('')+'</details>':''}
      </section><section class="panel">
        ${head('训练笔记',emit('新增笔记 ›','preview_training_memory'))}
        <p class="note">笔记保留你的原话。偏好笔记会供复核，只有已确认的排课偏好用于自动排课。</p>
        <div class="st-journal">${events.map(r=>`<article><div class="row"><b>${kinds[r.kind]||'训练笔记'}</b><small>${when(r.occurred_at)}</small></div>
        ${noteValues(r.fields)}</article>`).join('')||'<p class="muted">暂无笔记</p>'}</div>
      </section></div>
      <section class="panel">${head('专项阈值',emit('录入测试 ›','preview_sport_calibration'))}
        <div class="st-three">${p.calibrations.map(c=>{
          const [label,glyph,tint]=symbols[c.sport];
          const unit=c.sport==='running'?'/km':c.sport==='swimming'?'/100 m':'W';
          const value=n=>c.sport==='cycling'?number(n):pace(n);
          return `<div style="--tint:${tint}"><div class="row"><span class="st-label">${icon(glyph)} ${label}</span><small>${calibration[c.status]||'缺少证据'}</small></div>
           <h2>${finite(c.value)?value(c.value)+' '+unit:'—'}</h2><small>${esc(c.tested_on||'暂无测试日期')} ${esc(c.protocol)}</small>
           ${Object.entries(c.reference_bands||{}).map(([k,v])=>line(({easy:'轻松',steady:'稳定',threshold:'阈值'})[k],value(v.min)+' – '+value(v.max))).join('')}
           <div><button class="link" data-job="preview_sport_calibration" data-sport="${c.sport}">更新${label}阈值 ›</button></div></div>`;
        }).join('')}</div>
      </section>
      <div class="st-grid"><section class="panel">${head('目标与计划',nav('查看课表 ›','progress'))}
        ${g.confirmed_goals.map(row=>line(esc(row.title),esc(row.deadline||'未设置期限'))).join('')||'<p class="muted">暂无已确认目标</p>'}
        <div class="row">${emit('创建目标','propose_goal')}${emit('历次课表','list_training_plans')}</div></section>
        <section class="panel">${head('成长记录',emit('详细画像 ›','get_growth_profile'))}
        <p class="note">最近 ${g.window_days} 天的训练和决策反馈。</p>
        ${line('完成反馈中当日有活动',number(g.objective_activity_days))}${line('本人反馈',number(g.outcome_count)+' 次')}${line('确认完成',number(g.completed_count)+' 次')}
        ${line('适应建议',g.active_adaptation?'已启用':g.candidate_adaptation?'有待确认的建议':'暂无生效建议')}
        <div class="row">${emit('查看决策','list_training_decisions')}${emit('成长历史','list_growth_history')}</div></section>
      </div>`;
  }
  const runState={running:'同步中',completed:'同步完成',failed:'同步失败',unavailable_or_invalid:'未接入或授权不可用'};
  const hardwareLabel=(d,hw)=>[d.label,hw.model,hw.alias].filter(Boolean).join(' · ');
  async function devicesByActivity(api){
    const p=await fetchOnce({api},'personal');
    const map=new Map();
    for(const d of p.devices)for(const hw of d.hardware){
      for(const id of hw.activity_ids||[])map.set(id,hardwareLabel(d,hw));
    }
    return map;
  }
  const hasHistory=d=>Boolean(d.count||d.policy||d.last_run||d.last_query);
  function device(item){
    const state=item.last_run,policy=item.policy,c=item.coverage,query=item.last_query;
    const active=hasHistory(item);
    const badge=policy?.enabled?'已启用后台同步':policy?'后台已停用':item.count?'有入库记录':query?'有查询记录':'未发现同步记录';
    return `<details class="st-device" ${active?'open':''}><summary>
      <span class="st-source"><b>${esc(item.label)}</b><small>${badge}</small></span>
      <span class="st-tag">${number(item.activities)} 次运动</span></summary>
      ${active?`<div class="st-device-body"><div>
        ${line('入库记录',number(item.count)+' 条')}${line('记录区间',item.first?esc(item.first)+' 至 '+esc(item.last):'—')}
        ${line('最近成功',when(item.last_success_at))}${state?line('最近运行',esc(runState[state.status]||state.status)+' · '+when(state.completed_at||state.started_at)):''}
        ${state?.error_type?line('错误类别',esc(state.error_type)):''}
        ${query?line('最近主动查询',esc(runState[query.status]||query.status)+' · '+when(query.queried_at)):''}
        ${query?line('查询区间',esc(query.start_date)+' 至 '+esc(query.end_date)):''}
        ${query?line('新增 / 更新 / 重复',[query.inserted,query.updated,query.duplicates].map(x=>number(x)).join(' / ')):''}
      </div><div>
        ${policy?line('同步间隔',number(policy.interval_minutes)+' 分钟')+line('回查范围',number(policy.lookback_days)+' 天')+
          line('下次计划时间',policy.enabled?when(policy.next_run_at):'已停用')+line('通知方式',esc(({off:'关闭',all:'全部','actionable-digest':'重点即时与摘要'})[policy.notification_mode]||policy.notification_mode)):''}
        ${c?line('完整 / 部分 / 仅摘要',[c.complete,c.partial,c.summary_only].map(x=>number(x)).join(' / ')):''}
        ${item.hardware.map(row=>`<div class="st-hardware"><b>${esc(row.model||row.alias||'未标注型号')}</b><button class="link" data-hardware="${esc(hardwareLabel(item,row))}">${number(row.activities)} 次 ›</button><small>${esc(row.first)} — ${esc(row.last)}</small></div>`).join('')}
      </div></div>`:'<p class="note">本机尚无此来源的入库记录或已知同步状态。首次连接需要先在本机授权。</p>'}
      <button class="link" data-connect="${esc(item.source)}">查看接入步骤 ›</button>
      ${item.on_demand?'<button class="link" data-job="query_device_source" data-source="'+esc(item.source)+'">选择日期并核对导入 ›</button>':''}
    </details>`;
  }
  function inventoryLink(kind){
    const page={activity:'analysis',goal:'progress','training-plan':'progress','training-preference':'profile','context-event':'profile','sport-calibration':'profile'}[kind];
    const measure={'body-battery':'body_battery','stress':'average_stress','hrv':'last_night_avg_ms','steps':'steps','heart-rate':'resting_hr','sleep':'sleep_minutes','body-weight':'weight_kg'}[kind];
    if(page)return nav('查看 ›',page);
    if(measure)return '<button class="link" data-view="'+measure+'">查看 ›</button>';
    return nav('查看 ›','health');
  }
  function devices(root,p){
    const existing=p.devices.filter(hasHistory),unused=p.devices.filter(d=>!hasHistory(d));
    const enabled=existing.some(d=>d.policy?.enabled);
    const connect='<button class="'+(enabled?'outline':'primary')+'" data-connect="choose">'+(existing.length?'添加设备或文件':'连接运动设备')+'</button>';
    const sync=enabled?emit('核对并同步','run_sync_now','primary'):'';
    const notice=emit('通知中心','list_notifications','outline');
    const check=emit('检查连接状态 ›','get_device_connection_status');
    const help=existing.length?
      `<section class="panel st-equipment">${head('我的数据来源',check)}
        ${existing.map(device).join('')}
        <p class="note">这里显示本机保留的同步记录。更换设备或登录过期时，可重新检查连接。</p>
      </section>`:
      `<section class="panel st-source-start">${head('你用什么记录训练？',check)}
        <p>选择手表或健康应用，按提示完成授权和首次导入。佳明跑步有定位时，还能在地图上看到足迹。</p>
        <div class="st-actions">${connect}<button class="outline" data-connect="file">从文件导入</button>
          <button class="link" data-job="preview_training_memory" data-kind="activity">没有设备，手动记录</button></div>
      </section>`;
    root.innerHTML=title('设备与同步','',notice+(existing.length?connect:'')+sync)+help+`
      ${unused.length?'<details class="panel"><summary>其他可用来源 · '+unused.length+'</summary>'+unused.map(device).join('')+'</details>':''}
      ${!p.inventory.length&&!p.retired_total?emit('查看数据质量 ›','get_data_quality'):`<section class="panel st-inventory">${head('数据清单',emit('查看数据质量 ›','get_data_quality'))}
      <p class="note">共有 ${number(p.total)} 条当前有效记录，另有 ${number(p.retired_total)} 条已替换或撤回的历史版本。不同类型记录可能描述同一天。</p>
      <div class="table"><table><thead><tr><th>类型</th><th>有效记录</th><th>最早日期</th><th>最近日期</th><th>来源</th><th></th></tr></thead><tbody>
      ${p.inventory.map(item=>`<tr><td>${esc(item.label)}</td><td>${number(item.count)}</td><td>${esc(item.first)}</td><td>${esc(item.last)}</td>
        <td>${(item.sources||[]).map(s=>esc(s.label)+' · '+number(s.count)).join('、')}</td><td>${inventoryLink(item.kind)}</td></tr>`).join('')}
      </tbody></table></div><small>检查于 ${when(p.checked_at)}　·　${esc(p.profile.timezone)}</small></section>`}`;
  }
  function render(target,d,s,id){
    const container=el('main'),root=document.createElement('div');
    container.replaceChildren(root);
    root.className='st-root st-'+target+'-page';
    root.onclick=e=>{
      const b=e.target.closest('button');if(!b)return;
      const {session,jump,job,view,date,source,sport,hardware}=b.dataset;
      if(b.dataset.connect)Journey.connect(b.dataset.connect==='choose'?null:b.dataset.connect,personal);
      else if(session)s.route('analysis',session);
      else if(hardware)s.route('analysis','',{hardware});
      else if(jump)s.route(jump,b.dataset.day||'');
      else if(job)s.openTool(job,b.dataset.kind?{kind:b.dataset.kind}:date?{date}:source?{source}:sport?{sport}:{});
      else if(view)s.route('health',view);
    };
    const personal=fetchOnce(s,'personal');
    personal.then(p=>{
      if(cache.get('personal')!==personal)return;
      el('account').textContent=p.profile.display_name;
      el('initial').textContent=(p.profile.display_name||'T').slice(0,1).toUpperCase();
      el('accountInfo').textContent=number(d.activities.length)+' 次训练 · 本机';
    }).catch(()=>{});
    if(target==='today'){home(root,d,{...s,personal});return}
    if(target==='trends'){trends(root,d,s);return}
    root.innerHTML='<div class="panel empty">正在读取本机档案…</div>';
    const request=target==='health'?fetchOnce(s,'wellness'):personal;
    request.then(report=>{
      if(!root.isConnected)return;
      if(target==='health')health(root,d,s,report,id);
      if(target==='profile')profile(root,report);
      if(target==='devices')devices(root,report);
    }).catch(()=>{
      root.innerHTML='<div class="panel empty">读取未完成。请使用顶部的刷新按钮重试。</div>';
    });
  }
  return {render,clear,devicesByActivity};
})();
