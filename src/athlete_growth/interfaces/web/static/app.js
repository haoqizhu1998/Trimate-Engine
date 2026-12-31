'use strict';

const $ = id => document.getElementById(id);
const boot = location.hash.slice(1);
if (boot) {
  history.replaceState(null, '', '/');
  sessionStorage.setItem('trimate-session', boot);
}
const token = sessionStorage.getItem('trimate-session') || '';
const html = value => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
})[c]);
const icon = id => `<svg aria-hidden="true"><use href="#${id}"/></svg>`;
const fmt = (v, n=0) => Number.isFinite(v) ? v.toLocaleString('zh-CN',{
  maximumFractionDigits:n, minimumFractionDigits:n
}) : '—';
const pad = v => String(v).padStart(2,'0');
const clock = min => {
  if (!Number.isFinite(min)) return '—';
  const s=Math.round(min*60);
  return (s>=3600 ? Math.floor(s/3600)+':' : '') + pad(Math.floor(s/60)%60)+':'+pad(s%60);
};
const duration = v => {
  if (!Number.isFinite(v)) return '—';
  const t = Math.round(v);
  return (t>=60?Math.floor(t/60)+'<span class="unit">时</span>':'')+
    t%60+'<span class="unit">分</span>';
};
const km = a => Number.isFinite(a.distance_m) ? fmt(a.distance_m/1000,2)+' km' : '—';
const sports = {
  running:['跑步','#78edc1','running'], cycling:['骑行','#79b4ff','cycling'],
  swimming:['游泳','#c2a5fd','swimming'],triathlon:['铁三','#ffbb72','wave'],
  other:['其他','#a0b3bd','load']
};
const sportIcon = key => `<span class="sport" style="--color:${sports[key][1]}">${icon(sports[key][2])}</span>`;
const dateMs = s => Date.parse(s+'T00:00:00Z');
const daysAgo = s => (dateMs(data.date)-dateMs(s))/86400000;
const md = s => s.slice(5).replace('-','/');
const dayName = s => '周'+'日一二三四五六'[new Date(dateMs(s)).getUTCDay()];
const risk = {low:'低风险',unknown:'准备度未知',moderate:'注意恢复',high:'高风险'};
const pressed = (b,on) => b.setAttribute('aria-pressed',String(on));
let data, statusInfo, page='today', trend=7;
let detailVersion=0, mapName='fog', toastTimer=0, modalVersion=0;
const coachButton = `<button class="primary" id="coach">${icon('star')} DeepSeek 解读</button>`;

async function api(path, body) {
  const headers={'X-Trimate-Session':token};
  if (body) headers['Content-Type']='application/json';
  let r;
  try {
    r=await fetch('/api/'+path,{headers,method:body?'POST':'GET',body:body?JSON.stringify(body):undefined});
  } catch {
    throw Error('无法连接本机服务，请重新打开 Trimate 启动器。');
  }
  if (!r.ok) {
    const err=await r.json().catch(()=>({}));
    throw Error(err.error || '请求未完成，请稍后再试。');
  }
  return r.json();
}
function toast(s) {
  $('toast').textContent=s;
  $('toast').hidden=false;
  clearTimeout(toastTimer);
  toastTimer=setTimeout(()=>$('toast').hidden=true,2600);
}
let currentId='', currentParams={}, todayPending=false;
// Keep dates, workouts, and filters only in this document. Browser history
// contains an opaque position, never the contents of a record or a form.
let cursor=-1;
const views=new Map();
const back=$('joBack');
back.onclick=()=>{if(views.has(cursor-1))history.back()};
window.addEventListener('popstate',e=>{
  if(!data)return;
  const pos=e.state?.trimate;
  if($('dialog').open)$('dialog').close();
  if(!views.has(pos)){
    cursor=-1;views.clear();route('today');return;
  }
  cursor=pos;
  const prior=views.get(cursor);
  route(prior.page,prior.id,prior.params,true);
});
const openTool=(id,prefill={})=>route('tools',id,prefill);
const openMap=id=>route('explore',id,{mode:'routes'});
function route(target, id='', params={},replace=false) {
  if(!data)return;
  todayPending=false;
  if(cursor<0){
    cursor=0;history.replaceState({trimate:0},'','/');
  }else if(!replace){
    for(const n of views.keys())if(n>cursor)views.delete(n);
    history.pushState({trimate:++cursor},'','/');
    views.delete(cursor-60);
  }
  $('accountMenu').open=false;
  back.disabled=!views.has(cursor-1);
  back.title=back.disabled?'返回上一页':'返回'+document.querySelector('nav [data-page="'+views.get(cursor-1).page+'"]').textContent.trim();
  $('joChanged').hidden=true;
  TrimateMap.close();
  const current=++detailVersion;
  page=target;currentId=id;
  // A user refresh must get fresh matches from the new map snapshot.
  const {initialMatches,...persisted}=params;
  if(target==='explore'){
    mapName=params.mode||mapName;
    persisted.mode=mapName;
  }
  currentParams=persisted;
  const view={page:target,id,params:persisted};
  views.set(cursor,view);
  $('reload').classList.remove('new-info');
  $('reload').title='重新读取本机记录';
  document.body.dataset.view=target;
  if(page!=='explore')$('mapHolder').replaceChildren();
  const parent={trends:'analysis',progress:'calendar',season:'calendar'}[page]||page;
  document.querySelectorAll('[data-page]').forEach(b=>pressed(b,b.dataset.page===page||
    (parent!==page&&parent===b.dataset.page)));
  const group=parent==='analysis'&&!id?[['analysis','训练记录'],['trends','年轮与趋势']]:
    parent==='calendar'?[['calendar','训练日历'],['season','耐力教练'],['progress','恢复与计划']]:
    ['devices','profile'].includes(page)?[['profile','档案与偏好'],['devices','设备与同步']]:[];
  const sub=$('tmSub');
  sub.hidden=!group.length;
  sub.innerHTML=group.map(([key,label])=>`<button data-section="${key}" aria-pressed="${key===page}">${label}</button>`).join('');
  sub.onclick=e=>{const key=e.target.closest('button')?.dataset.section;if(key&&key!==page)route(key)};
  $('main').hidden=target==='explore';
  $('explore').hidden=target!=='explore';
  const studio={api,route,openTool,openMap,ask,trendChart,coachButton,toast,modal,
    state:persisted};
  if(['today','health','profile','devices','trends'].includes(target)){
    TrimateStudio.render(target,data,studio,id);
  }
  if(target==='analysis'){
    $('main').innerHTML='<div class="panel empty">正在读取训练历史…</div>';
    TrimateStudio.devicesByActivity(api).catch(()=>new Map()).then(deviceLabels=>{
      if(current===detailVersion)renderHistory(data,{
        id,api,ask,openTool,openMap,route,deviceLabels,selectedHardware:params.hardware||'',
        review:params.review,initialMatches,restore:params.restore,
        remember:state=>{if(current===detailVersion)persisted.restore=state}
      });
    });
  }
  if(target==='calendar')renderCalendar(data,id=>route('analysis',id),{
    day:id,health:day=>route('health',day),openTool
  });
  if(target==='season')renderSeason({api,state:persisted,isCurrent:()=>current===detailVersion});
  if(target==='progress'){
    $('main').innerHTML='<div class="panel empty">正在读取恢复趋势与课表…</div>';
    api('progress').then(report=>{if(current===detailVersion)renderProgress(report,openTool)})
      .catch(e=>{if(current===detailVersion)$('main').textContent=e.message});
  }
  if(target==='tools'){
    $('main').innerHTML='<div class="panel empty">正在载入训练工具…</div>';
    api('catalog').then(c=>{if(current===detailVersion)renderWorkbench(c,data,api,id,refreshData,params)})
      .catch(e=>{if(current===detailVersion)$('main').textContent=e.message});
  }
  if(target==='explore')TrimateMap.open({
    api, requestedId:id, canOpen:id=>data.activities.some(r=>r.id===id),
    open:id=>route('analysis',id),
    devices:()=>route('devices'),
    changed:async n=>{
      await observeChanges();
      if(current===detailVersion&&n)toast('已同步 '+n+' 条新轨迹，地图已更新');
    },
    help:()=>{modal('地图怎样更新',`<div class="stack">
      <p>新跑步入库后，打开地图会读取最新记录。停留在此页时约每 15 秒检查一次，切回前台也会检查。佳明同步依赖原有设备连接与后台任务。</p>
      <p>以定位点沿途所选半径点亮，按约 50 米网格去重估算。累计面积按所选时段计算。本次新增与同区此前所有可用定位比较，跨月也会去重。金色格子标出本次新增。包含路外与水面，不代表实际走过的街道面积。</p>
      <p>热力图显示路线叠加的密集程度。橙色标出时间轴当前这次，回放按跑步先后顺序播放。成就按筛选范围统计，可悬停查看门槛。</p>
      <p>区域按轨迹中心与离线底图附近的地点归组，非行政边界。新地点即使没有街道底图仍能点亮。个人位置仅在本机显示，请谨慎分享截图。</p>
      <p class="small muted">底图来自 © OpenStreetMap 贡献者（ODbL）、Geofabrik、Natural Earth。</p>
      <button id="syncAction" class="outline">查看设备同步状态</button>
    </div>`);
    $('syncAction').onclick=()=>{$('dialog').close();route('tools','get_sync_status')};
    }
  },mapName);
  window.scrollTo(0,0);
}
async function refreshData() {
  try {
    const report=await api('dashboard');
    TrimateStudio.clear();data=report;
    paintSync();
  }catch(e){toast('本机数据已变化，请重新读取。')}
}
let polling=false;
function repaintToday(){
  if(!todayPending||page!=='today'||!data||document.hidden||$('dialog').open||$('reload').disabled||
     document.querySelector('#main :focus-visible, #joChanged :focus-visible'))return;
  const top=window.scrollY;
  route('today','',currentParams,true);
  window.scrollTo(0,top);
}
// Let the next control take focus before deciding whether to replace the page.
document.addEventListener('focusout',()=>{
  if(todayPending)requestAnimationFrame(repaintToday);
});
async function observeChanges(){
  if(!data||polling||document.hidden||$('dialog').open||$('reload').disabled)return;
  polling=true;
  const original=data;
  try{
    const check=await api('revision');
    if(data&&$('sync').textContent.startsWith('连接中断'))paintSync(false);
    if(data!==original||$('dialog').open)return;
    if(check.revision===data.revision)return repaintToday();
    const snapshot=await api('dashboard');
    if(data!==original||$('reload').disabled||$('dialog').open||snapshot.revision===data.revision)return;
    const prior=data.activities[0]?.id;
    const alerted=!$('joChanged').hidden;
    TrimateStudio.clear();data=snapshot;paintSync();
    // GPS and activity summaries refresh independently. Keep the current map view.
    if(page==='explore'){TrimateMap.refreshDetail();return}
    // Never silently reset a form or a user's historical drill-down.
    if(page==='today'){
      todayPending=true;
      repaintToday();
      if(!todayPending)return;
    }
    $('reload').classList.add('new-info');
    $('reload').title='记录已变化，点击刷新当前页';
    const latest=data.activities[0];
    if(latest&&(prior!==latest.id||alerted)){
      $('joChanged').querySelector('span').textContent='最近训练已更新 · '+latest.date+' '+latest.sport_label+' '+km(latest);
      $('joOpen').textContent='查看训练 ›';
      $('joOpen').onclick=()=>route('analysis',latest.id);
      $('joChanged').hidden=false;
    }else if(!latest)$('joChanged').hidden=true;
  }catch{
    $('sync').textContent='连接中断 · 请刷新';
    $('reload').classList.add('new-info');
    $('reload').title='连接中断，点击重新读取';
    $('sync').className='bad';
  }finally{polling=false}
}
document.addEventListener('visibilitychange',observeChanges);
setInterval(observeChanges,30000);
function paintSync(clearAlert=true){
    if(clearAlert){
      $('reload').classList.remove('new-info');
      $('reload').title='重新读取本机记录';
    }
    const s=data.sync;
    const label={completed:'已同步',failed:'同步失败',running:'同步中',unknown:'无同步记录'};
    const time=s.at?' · '+s.at.slice(5,16).replace('T',' ').replace('-','/'):'';
    $('sync').textContent=(label[s.status]||label.unknown)+time;
    $('sync').className=s.status==='completed'?'ok':s.status==='failed'?'bad':'';
    $('sync').title=(s.source||'本机')+' · '+data.timezone;
}
function leaveDashboard(){
  ++detailVersion;
  TrimateMap.close();data=null;todayPending=false;
  views.clear();cursor=-1;currentParams={};currentId='';page='today';
  back.disabled=true;back.title='返回上一页';
  $('tmSub').hidden=true;
  $('joChanged').hidden=true;
  $('mapHolder').replaceChildren();
  $('main').hidden=false;$('explore').hidden=true;
}
async function refresh() {
  $('reload').disabled=true;
  try{
    TrimateStudio.clear();
    statusInfo=await api('status');
    if(statusInfo.setup){
      leaveDashboard();Journey.welcome();return;
    }
    data=await api('dashboard');
    paintSync();
    route(page,currentId,currentParams,true);
  }catch(e){
    leaveDashboard();
    document.body.dataset.view='error';
    $('sync').textContent='未连接';
    $('main').innerHTML=`<div class="panel empty"><h2>未能读取本机档案</h2><p>${html(e.message)}</p><button class="outline" id="retry">重新读取</button></div>`;
    $('retry').onclick=refresh;
  }finally{$('reload').disabled=false}
}
function trendChart() {
  const step=trend===7?1:trend===28?2:trend===90?6:25;
  const count=Math.ceil(trend/step);
  const series=Array.from({length:count},(_,i)=>{
    const from=Math.min(trend-1,(count-i)*step-1), to=(count-i-1)*step;
    const date=d=>new Date(dateMs(data.date)-d*86400000).toISOString().slice(0,10);
    return {start:date(from),end:date(to),mins:{},total:0};
  });
  const rows=data.activities.filter(a=>daysAgo(a.date)>=0&&daysAgo(a.date)<trend);
  let total=0,missing=0;
  for(const a of rows){
    if(!Number.isFinite(a.duration_min)){missing++;continue}
    const bin=series[count-1-Math.floor(daysAgo(a.date)/step)];
    bin.mins[a.sport]=(bin.mins[a.sport]||0)+a.duration_min;
    bin.total+=a.duration_min;total+=a.duration_min;
  }
  const scale=30*Math.max(1,Math.ceil(Math.max(...series.map(s=>s.total))/30));
  const active=Object.keys(sports).filter(k=>rows.some(a=>a.sport===k));
  const bars=series.map((s,i)=>{
    const present=active.filter(k=>s.mins[k]);
    const label=trend===7?dayName(s.start):(i%3===0||i===count-1?md(s.start):'');
    const desc=present.map(k=>sports[k][0]+' '+fmt(s.mins[k],1)+' 分钟').join('<br>')||'无时长记录';
    const title=md(s.start)+(step===1?'':' – '+md(s.end));
    const pieces=present.map(k=>`<i class="part" style="height:${s.mins[k]/scale*100}%;--color:${sports[k][1]}"></i>`).join('');
    return `<div class="column" tabindex="0" aria-label="${title} ${desc.replaceAll('<br>',' ')}">${pieces}<span class="axis">${label}</span><div class="tip">${title}<br>${desc}</div></div>`;
  }).join('');
  $('chart').innerHTML=`<div class="row"><h2>训练时长</h2><div class="switch">${[7,28,90,365].map(d=>`<button data-trend="${d}" aria-pressed="${d===trend}">${d} 天</button>`).join('')}</div></div>
  <div class="overview"><b class="big">${rows.length>missing?duration(total):'—'}</b><small>${rows.length} 次训练</small><small>${step===1?'每日':'每 '+step+' 天'} · 分钟</small></div>
  <div class="plot"><div class="gridline">${[3,2,1].map(n=>`<div><span>${scale*n/3}</span></div>`).join('')}</div>${bars}</div>
  <div class="legend">${active.map(k=>`<span class="marker" style="--color:${sports[k][1]}">${sports[k][0]}</span>`).join('')}${rows.length?'':'本时段无活动记录'}${missing?' · '+missing+' 次缺时长':''}</div>`;
  $('chart').querySelectorAll('button').forEach(b=>b.onclick=()=>{trend=Number(b.dataset.trend);trendChart()});
}
function modal(title,content){
  ++modalVersion;
  $('dialogTitle').textContent=title;
  $('dialogBody').innerHTML=content;
  if(!$('dialog').open)$('dialog').showModal();
  $('dialog').scrollTop=0;
  return modalVersion;
}
function configure(back){
  if(!statusInfo)return toast('请先连接本机服务。');
  const source=statusInfo.source;
  const labels={session:'本次运行已配置',file:'已保存到本机档案',environment:'正在使用环境变量',none:'尚未配置密钥',unsafe:'本机密钥权限异常'};
  const canClear=source==='session'||statusInfo.saved;
  const v=modal('模型设置',`<form id="keyForm">
    <div class="notice"><h3>DeepSeek Flash · ${labels[source]}</h3><p>日常看板和分圈由本机计算。只有确认发送时才会调用 DeepSeek，按你的 API 账户计费。</p></div>
    <label class="field">DeepSeek API Key<input type="password" id="key" minlength="12" maxlength="512" autocomplete="off" required placeholder="在本机输入密钥"></label>
    <label class="check"><input type="checkbox" id="persist" ${source==='environment'?'disabled':''}>保存到本机私有档案（限本用户读取的明文文件）</label>
    <small>默认仅本次运行有效。${source==='environment'?'环境变量优先于文件。':''}密钥不会回显。<a href="https://platform.deepseek.com/api_keys" target="_blank" rel="noopener noreferrer">获取 API Key ↗</a></small>
    <p id="keyError" class="danger"></p>
    <div class="buttons">${canClear?'<button type="button" class="danger" id="forget">移除密钥</button>':''}<button type="button" class="outline" id="cancel">取消</button><button class="primary">应用设置</button></div>
    </form>`);
  const done=()=>back?back():$('dialog').close();
  $('cancel').onclick=done;
  async function update(body){
    const form=$('keyForm');
    form.querySelectorAll('button').forEach(b=>b.disabled=true);
    try{
      statusInfo=await api('key',body);
      if(v!==modalVersion)return;
      done();toast(body.action==='clear'?'已移除本机设置，环境变量不受影响':'设置已生效，未发起付费请求');
    }catch(e){if(v===modalVersion)$('keyError').textContent=e.message}
    finally{form.querySelectorAll('button').forEach(b=>b.disabled=false)}
  }
  $('keyForm').onsubmit=e=>{
    e.preventDefault();
    if($('persist').checked&&statusInfo.saved&&!confirm('确定替换当前档案已保存的 DeepSeek 密钥？'))return;
    const key=$('key').value.trim();$('key').value='';
    update({action:$('persist').checked?'save':'session',key});
  };
  if(canClear)$('forget').onclick=()=>{
    if(confirm('移除此服务内存中和当前档案保存的密钥？环境变量不受影响。'))update({action:'clear'});
  };
}
function ask(id,prior){
  const a=data.activities.find(item=>item.id===id);
  if(id&&!a)return toast('请重新选择记录。');
  const title=a?`${a.date} · ${sports[a.sport][0]} · ${clock(a.duration_min)}`:'今日状态与近 7 天训练';
  const v=modal('DeepSeek 解读',`<form id="questionForm">
    <div class="notice"><h3>${title}</h3><p>${a?'仅使用本次活动指标和可用的分圈汇总。':'使用身体指标、签到和同步状态，以及今天和近 7 天的活动汇总。'}地图、设备编号及个人档案不随数据发送。</p></div>
    <label class="field">这次想了解什么？<textarea id="question" maxlength="500" required></textarea></label>
    <p class="small muted">问题会原样包含在预览里，请勿填写密钥、姓名或住址。相同输入的结果会在本次服务中复用。</p>
    <p class="danger" id="previewError"></p><div class="buttons"><button type="button" id="config" class="link">${statusInfo.configured?'已配置 · 模型设置':'配置密钥'}</button>
    <button id="preview" class="primary">预览发送内容</button></div></form>`);
  $('question').value=prior??(id?'这次训练的节奏与前后程表现如何？有哪些数据值得留意？':'结合今天的身体指标和近 7 天训练，哪些变化值得关注？');
  $('config').onclick=()=>{const q=$('question').value;configure(()=>ask(id,q))};
  $('questionForm').onsubmit=async e=>{
    e.preventDefault();
    const question=$('question').value.trim();
    if(!question)return;
    $('preview').disabled=true;$('preview').textContent='生成预览…';
    try {
      const p=await api('preview',{id,question});
      if(v!==modalVersion)return;
      if(p.cached)answer(p,id,question);
      else preview(p,id,question);
    }catch(err){
      if(v===modalVersion){
        $('previewError').textContent=err.message;
        $('preview').disabled=false;$('preview').textContent='重新预览';
      }
    }
  };
}
function preview(p,id,question){
  const ready=statusInfo.configured;
  const v=modal('核对发送内容',`<div class="stack">
    <p>本次将向 <b>${html(p.model)}</b> 发送下列信息。输出最多 ${p.max_tokens} tokens，按 API 用量计费。</p>
    <details open><summary>问题与训练摘要</summary><pre>${html(JSON.stringify(p.data,null,2))}</pre></details>
    <details><summary>解读规则</summary><p class="note">${html(p.system)}</p></details>
    <p class="muted small">预览 5 分钟内有效，仅授权本次调用。${ready?'':'尚未配置密钥，设置后请重新核对。'}</p>
    <p id="sendError" class="danger"></p>
    <div class="buttons"><button id="edit" class="outline">返回修改</button><button class="primary" id="send">${ready?'确认发送给 DeepSeek':'设置密钥'}</button></div></div>`);
  $('edit').onclick=()=>ask(id,question);
  $('send').onclick=async()=>{
    if(!ready){configure(()=>ask(id,question));return}
    $('send').disabled=true;$('edit').disabled=true;$('send').textContent='正在解读…';
    try{
      const result=await api('analyze',{token:p.token,consent:true});
      if(v===modalVersion)answer(result,id,question);
    }catch(e){
      if(v===modalVersion){
        $('sendError').textContent=e.message+' 未自动重试。本机分析仍可查看。';
        $('send').hidden=true;$('edit').disabled=false;$('edit').textContent='返回重新预览';
      }
    }
  };
}
function answer(result,id,question){
  const usage=result.usage||{};
  const cost=result.cached?'复用本次运行结果，未重新计费':Number.isFinite(usage.total_tokens)?
    `输入 ${usage.prompt_tokens} · 输出 ${usage.completion_tokens} tokens`:'本次未返回用量';
  modal('DeepSeek 解读',`<div class="stack"><small>${html(result.model)}　·　${html(cost)}</small>
    <p class="muted">${html(question)}</p><div class="answer">${html(result.text)}</div>
    <p class="muted small">模型仅作解读，请以本机安全提示为准。未改变训练计划。</p>
    <div class="buttons"><button id="another" class="outline">换个问题</button><button id="done" class="primary">完成</button></div></div>`);
  $('done').onclick=()=>$('dialog').close();
  $('another').onclick=()=>ask(id,'');
}
$('tmHome').onclick=()=>route('today');
$('settings').onclick=()=>{$('accountMenu').open=false;configure()};
document.addEventListener('click',e=>{
  const menu=$('accountMenu');
  if(menu.open&&!menu.contains(e.target))menu.open=false;
});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&$('accountMenu').open){
    $('accountMenu').open=false;$('accountMenu').querySelector('summary').focus();
  }
});
$('exit').onclick=()=>$('dialog').close();
$('dialog').onclose=()=>{if(!$('dialog').open){++modalVersion;$('dialogBody').replaceChildren()}};
document.querySelectorAll('[data-page]').forEach(b=>b.onclick=()=>route(b.dataset.page));
document.querySelectorAll('[data-map]').forEach(b=>b.onclick=()=>{mapName=b.dataset.map;currentParams.mode=mapName;TrimateMap.setMode(mapName)});
$('reload').onclick=refresh;
Journey.bind();
refresh();
