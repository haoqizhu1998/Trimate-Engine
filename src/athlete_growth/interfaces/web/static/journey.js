/* Private first launch, device help, contextual actions and local command picker. */
window.Journey=(()=>{
  'use strict';
  function artwork(){
    const point=(a,r)=>[150+r*Math.sin(a),150-r*Math.cos(a)].map(x=>x.toFixed(1)).join(',');
    const strokes=Array.from({length:168},(_,i)=>{
      const a=i*Math.PI/84;
      const r=72+Math.abs(39*Math.sin(a*3)+17*Math.cos(a*9))+12*Math.sin(i*13);
      return `<path stroke="${['#67f1bd','#78bfff','#b3a0ff'][Math.floor(i/56)]}" d="M${point(a,58)} L${point(a,r)}"/>`;
    }).join('');
    return `<svg viewBox="0 0 300 300" class="jo-art" aria-hidden="true"><circle cx="150" cy="150" r="140" stroke="#42706e" stroke-dasharray="1 6"/><circle cx="150" cy="150" r="52" stroke="#385355"/>${strokes}<path d="M126 134h49l-17 32-5-9 8-15h-31zm8 14h17l-4 8 6 11-4 7z" stroke="none" fill="#69efc1"/></svg>`;
  }
  function welcome(){
    document.body.dataset.view='welcome';
    $('main').innerHTML=`<div class="jo-welcome panel">
      <section><div class="jo-logo">Trimate</div>
      <h1>每一次训练，都有迹可循。</h1>
      <p>把跑步、骑行、游泳和日常体感放到同一本训练日历里。数据保存在这台电脑上。</p>
      <form id="joSetup">
        <label class="field">怎么称呼你<input type="text" required id="joName" maxlength="48" autocomplete="off" placeholder="输入昵称"></label>
        <label class="field">训练时区<input required id="joZone" maxlength="80" list="joZones" autocomplete="off"><datalist id="joZones"></datalist></label>
        <small>训练按这个时区归日，默认使用公制。无需注册或配置模型。</small>
        <button class="primary" type="submit">核对档案 ${icon('chevron')}</button>
      </form>
      <div id="joConfirm" hidden class="stack"><div class="notice"><h3></h3><p></p></div>
        <small>确认后会在本机创建新档案。设备授权和同步可在建档后另行设置。</small>
        <div class="buttons"><button class="outline" id="joEdit">修改</button><button class="primary" id="joCreate">确认创建本机档案</button></div>
      </div><p id="joError" class="danger" role="alert"></p></section>
      <aside>${artwork()}<span>训练年轮 · 图形示意</span></aside></div>`;
    $('joZone').value=Intl.DateTimeFormat().resolvedOptions().timeZone||'Asia/Shanghai';
    for(const z of Intl.supportedValuesOf?.('timeZone')||['Asia/Shanghai','Asia/Hong_Kong','UTC']){
      $('joZones').append(new Option(z,z));
    }
    const form=$('joSetup'),check=$('joConfirm'),error=$('joError');
    let fields;
    form.onsubmit=e=>{
      e.preventDefault();
      fields={name:$('joName').value.trim(),timezone:$('joZone').value.trim()};
      if(!fields.name){error.textContent='请填写一个昵称。';$('joName').focus();return}
      try{new Intl.DateTimeFormat('zh-CN',{timeZone:fields.timezone})}
      catch{error.textContent='请选择有效的时区，例如 Asia/Shanghai。';$('joZone').focus();return}
      error.textContent='';
      check.querySelector('h3').textContent=fields.name;
      check.querySelector('p').textContent=fields.timezone+' · 公制';
      check.hidden=false;form.hidden=true;$('joEdit').focus();
    };
    $('joEdit').onclick=()=>{check.hidden=true;form.hidden=false;error.textContent='';$('joName').focus()};
    $('joCreate').onclick=async()=>{
      $('joCreate').disabled=$('joEdit').disabled=true;
      try{
        await api('setup',{...fields,consent:true});
        await refresh();
      }catch(e){
        error.textContent=e.message+' 如已提交，请刷新页面核对。';
        $('joCreate').disabled=$('joEdit').disabled=false;
      }
    };
  }
  const sources={
    'garmin-cn':['佳明中国区','在终端把邮箱换成自己的，登录后再执行第二行导入。默认列出最近 7 天，可按需修改日期。','athlete-growth garmin-cn-login --email "你的邮箱"'],
    'garmin-global':['佳明国际区','在本机终端按提示输入国际区的 Personal API Key。连接后会创建同步策略。第二行可立即导入最近 7 天。','athlete-growth garmin-global-connect'],
    coros:['高驰 COROS','试验性连接。按顺序执行，完成浏览器授权后再运行第三行和第四行。无法读到活动编号时可用导出文件。','athlete-growth coros-helper-install\nathlete-growth coros-login-start\nathlete-growth coros-login-finish'],
    suunto:['松拓 Suunto','先安装 suuntool 并在本机登录。完成后选择日期查询。','suuntool login'],
    zepp:['华米 / Amazfit','在 Mac 上打开 ZeppBridge，授权读取运动数据，再选择日期查询。'],
    'huawei-health':['华为运动健康','先在本机配置并授权华为运动健康 MCP 桥接，仅监听本机地址。完成后选择日期查询。'],
    'apple-health':['苹果健康','在 iPhone 授权 health-hub 采集，在 Mac 接收后把命令中的路径换成实际文件路径。','athlete-growth apple-health-hub-connect /path/to/health.sqlite'],
    file:['从文件导入','在本机终端中把示例路径换成你自己的活动文件。导入后回到这里刷新。','athlete-growth import-file /path/to/activities.csv']
  };
  function connect(initial){
    modal('接入训练数据',`<div class="stack"><label class="field">选择来源<select aria-label="选择来源" id="joSource"></select></label>
      <p id="joHow"></p><pre id="joCmd" tabindex="0"></pre>
      <details id="joPolicy" hidden><summary>可选 · 设置日常同步</summary>
        <p>在登录和首次同步成功后，下面的命令会设置或更新该来源的同步策略，每 30 分钟回查 3 天。后台自动执行还需要已安装的本机调度任务。</p>
        <pre></pre></details>
      <small>命令需在已安装 Trimate 的终端中执行。若指定了私有目录，请使用同一目录。设备密码和密钥只在本机授权时输入。</small>
      <div class="buttons"><button class="outline" id="joCheck">检查连接</button><button class="primary" id="joImport"></button></div></div>`);
    const list=$('joSource');
    for(const [key,[label]] of Object.entries(sources))list.add(new Option(label,key));
    if(Object.hasOwn(sources,initial))list.value=initial;
    const go=(id,prefill)=>{$('dialog').close();openTool(id,prefill)};
    $('joCheck').onclick=()=>go('get_device_connection_status');
    list.onchange=()=>{
      const key=list.value,[,desc,cmd]=sources[key];
      const start=new Date(Date.parse(data.date)-6*86400000).toISOString().slice(0,10);
      const initialSync=['garmin-cn','garmin-global','coros'].includes(key);
      $('joPolicy').hidden=!initialSync||key==='garmin-global';$('joPolicy').open=false;
      $('joPolicy').querySelector('pre').textContent='athlete-growth automation-configure --source '+key;
      $('joHow').textContent=desc;$('joCmd').hidden=!cmd;
      $('joCmd').textContent=(cmd||'')+(initialSync?'\nathlete-growth sync --source '+key+' --start '+start+' --end '+data.date:'');
      const query=['zepp','suunto','apple-health','huawei-health'].includes(key);
      $('joImport').textContent=query?'选择查询日期':'刷新本机记录';
      $('joImport').onclick=()=>{
        if(!query){$('dialog').close();refresh();return}
        go('query_device_source',{source:key});
      };
    };
    list.onchange();
  }
  function empty(root,d,s){
    root.innerHTML=`<div class="row head st-head"><div class="title"><h1>从这里开始</h1><span>${d.date}</span></div>
      <button class="outline" data-jump="devices">设备与同步 ${icon('chevron')}</button></div>
      <section class="panel jo-empty"><div><small>本机训练档案</small><h2>把第一次训练放进年轮</h2>
      <p>连接设备或导入文件，就能回看训练节奏、分圈和有定位的跑步路线。还没准备好设备，也能先记下今天的感受。</p>
      <div class="st-actions"><button id="joConnect" class="primary">接入训练数据 ${icon('chevron')}</button>
      <button class="outline" data-job="run_sync_now">已连接，核对同步</button></div></div>${artwork()}</section>
      <div class="st-three jo-first">
      ${[[d.today.check_in?'查看我的签到':'记录今天的体感','睡眠、疲劳和疼痛感受',d.today.check_in?'get_recent_check_ins':'preview_check_in','heart'],
          ['手动记录训练','录入未被设备记录的一次运动','preview_training_memory','running'],
          ['设定训练目标','从想完成的事情开始','propose_goal','star']].map(([label,hint,id,glyph])=>`<button class="panel" data-job="${id}">${icon(glyph)}<b>${label}</b><small>${hint}</small></button>`).join('')}
      </div><section id="joEarlyHealth" hidden><div class="row"><h2>已记录的身体数据</h2><button class="link" data-jump="health">查看趋势 ›</button></div><div id="stTiles" class="st-tiles"></div></section>`;
    $('joConnect').onclick=()=>connect();
    root.querySelector('[data-job="preview_training_memory"]').dataset.kind='activity';
  }

  function search(){
    if(!data||$('dialog').open)return;
    modal('快速查找',`<input id="joQuery" type="search" autocomplete="off" placeholder="搜训练名称、日期、HRV、改课、海报…" aria-label="搜索训练与功能">
      <div id="joResults"></div><small>↑ ↓ 选择　回车打开　Esc 退出</small>`);
    const input=$('joQuery'),list=$('joResults');
    const pages=[...document.querySelectorAll('nav [data-page]')].map(b=>({
      label:b.textContent.trim(),hint:'页面',run:()=>route(b.dataset.page)
    }));
    const synonyms={
      preview_plan_adjustment:'改课 调课 换课',preview_plan:'计划 排课 课表',
      preview_training_memory:'记录 练后感受 手动录入',preview_check_in:'打卡 身体状态',
      preview_training_decision:'今天怎么练',get_weekly_report:'复盘 周总结',
      preview_sport_calibration:'FTP CSS 阈值配速',get_training_load_context:'ACWR'
    };
    const actions=trimateActions().map(({id,label,group})=>({label,hint:group,keywords:synonyms[id],run:()=>openTool(id)}));
    const shortcuts=[
      {label:'七日回顾',hint:'训练时长对照',run:recap},
      {label:'连接设备与文件导入',hint:'接入指南',run:()=>connect()},
      ...Object.entries(sources).slice(0,-1).map(([id,[label]])=>({label,hint:'设备接入',run:()=>connect(id)})),
      ...[['睡眠','sleep_minutes'],['夜间 HRV','last_night_avg_ms'],['静息心率','resting_hr'],['身体电量','body_battery'],['步数','steps'],['压力','average_stress'],['体重','weight_kg']].map(([label,k])=>({label,hint:'身体数据',run:()=>route('health',k)})),
      ...[['城市迷雾','fog'],['跑步足迹','routes'],['热力图','heat']].map(([label,k])=>({label,hint:'探索世界',run:()=>route('explore','',{mode:k})}))
    ];
    const rows=data.activities.map(a=>({label:[a.sport_label,a.name].filter(Boolean).join(' · '),
      hint:a.date+' '+a.time,run:()=>route('analysis',a.id)}));
    let index=0;
    function mark(i){
      const items=list.querySelectorAll('button');if(!items.length)return;
      index=(i+items.length)%items.length;
      items.forEach((r,j)=>r.classList.toggle('jo-picked',j===index));
      items[index].scrollIntoView({block:'nearest'});
    }
    function paint(){
      const key=input.value.toLowerCase().trim(),terms=key.split(/\s+/);
      list.replaceChildren();
      function add(name,entries,limit){
        const hits=entries.filter(x=>terms.every(t=>[x.label,x.hint,x.keywords].join(' ').toLowerCase().includes(t)));
        if(!hits.length)return;
        const head=document.createElement('small');
        head.textContent=name+(hits.length>limit?' · 前 '+limit+' 条，共 '+hits.length+' 条':'');
        list.append(head);
        for(const item of hits.slice(0,limit)){
          const b=document.createElement('button'),title=document.createElement('span'),sub=document.createElement('small');
          title.textContent=item.label;sub.textContent=item.hint;b.append(title,sub);
          b.onclick=()=>{$('dialog').close();item.run()};
          list.append(b);
        }
      }
      if(!key){
        add('常用功能',actions.filter(a=>['体感签到','七天排课','调整单节课','生成训练海报','新增训练笔记','完整周报'].includes(a.label)),6);
        add('最近训练',rows.slice(0,4),4);
      }else{
        add('页面与数据',[...pages,...shortcuts],14);
        add('训练功能',actions,61);
        add('历史训练',rows,35);
      }
      if(!list.childElementCount)list.innerHTML='<p class="note">没有匹配结果。试试项目名或完整日期，如 2026-06-01。</p>';
      list.scrollTop=0;mark(0);
    }
    input.oninput=paint;
    input.onkeydown=e=>{
      if(e.isComposing)return;
      if(e.key==='Escape'){e.preventDefault();$('dialog').close();return}
      if(e.key==='ArrowUp'||e.key==='ArrowDown'){e.preventDefault();mark(index+(e.key==='ArrowUp'?-1:1))}
      if(e.key==='Enter'){e.preventDefault();list.querySelectorAll('button')[index]?.click()}
    };
    paint();input.focus();
  }
  // One invitation, chosen from observed state. Never infer readiness or completion.
  function focus(d){
    const t=d.today,r=d.activities[0],trained=r?.date===d.date;
    let heading,copy,label,job;
    const risk=t.risk==='high'||t.risk==='moderate';
    if(risk){
      heading=t.risk==='high'?'先留意身体信号':'今天注意恢复';
      copy=t.actions.join(' ');label='查看依据';job='get_today_report';
    }else if(d.sync.status==='failed'){
      heading='上次同步未完成';copy='目前展示的是本机已有记录。';label='检查同步';job='get_sync_status';
    }else if(trained){
      heading='今天已记录 '+d.activities.filter(a=>a.date===d.date).length+' 次训练';
      copy=d.plans.length?'课表完成情况由你核对，设备记录不会自动标为完成。':'记下训练后的疲劳和身体反应，日后可以一起回看。';
      label=d.plans.length?'核对课表':'记练后体感';job=d.plans.length?'list_plan_execution':'preview_training_memory';
    }else if(!t.check_in){
      heading='今天感觉怎么样？';copy='尚未签到，训练准备度未知。'+(d.plans.length?'今天有 '+d.plans.length+' 节计划课。':'');
      label='记录体感';job='preview_check_in';
    }else{
      heading='今日体感已记录';copy=t.actions.join(' ')||'可以查看今天的训练安排与判断依据。';
      label='查看今日选项';job='preview_training_decision';
    }
    return `<section class="jo-focus ${risk?'jo-caution':''}">${icon(risk?'heart':trained?'running':'wave')}<div><b>${html(heading)}</b><span>${html(copy)}</span></div><button class="link" data-job="${job}" ${job==='preview_training_memory'?'data-kind="body_status"':''}>${label} ${icon('chevron')}</button></section>`;
  }
  function bind(){
    $('joSearch').onclick=search;
    if(!/Mac|iPhone|iPad/.test(navigator.platform))$('joKeys').textContent='Ctrl K';
    document.addEventListener('keydown',e=>{
      if(e.isComposing||!data||$('dialog').open)return;
      if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){
        e.preventDefault();search();
      }
    });
    $('joDismiss').onclick=()=>{$('joChanged').hidden=true};
  }

  function compareWeek(activities,day,offset=0){
    const shift=n=>new Date(Date.parse(day)+n*86400000).toISOString().slice(0,10);
    function group(n){
      const end=shift(-7*n),start=shift(-7*n-6);
      const rows=activities.filter(a=>a.date>=start&&a.date<=end);
      const measured=rows.filter(a=>Number.isFinite(a.duration_min)&&a.duration_min>0);
      const minutes=measured.length?Math.round(measured.reduce((s,r)=>s+r.duration_min,0)):null;
      const days=new Set(rows.map(a=>a.date)).size;
      const longest=measured.reduce((best,r)=>!best||r.duration_min>best.duration_min?r:best,null);
      return {rows,days,start,end,minutes,longest,missing:rows.length-measured.length};
    }
    const current=group(offset),prior=group(offset+1);
    const delta=[current,prior].every(g=>g.minutes!==null&&!g.missing)?current.minutes-prior.minutes:null;
    return {current,prior,delta};
  }
  function recap(){
    modal('七日回顾','<div class="jo-recap"></div>');
    const host=$('dialogBody').querySelector('.jo-recap');
    let offset=0;
    function render(){
      const {current:c,prior:p,delta}=compareWeek(data.activities,data.date,offset);
      const time=g=>g.minutes===null?'—':(g.missing?'已知 ':'')+(g.minutes>=60?Math.floor(g.minutes/60)+' 小时 ':'')+g.minutes%60+' 分';
      const hasPrev=data.activities.some(a=>a.date<c.start);
      const line=delta===null?'有时段缺少活动或时长，仅展示已记录的部分。':
        (delta===0?'与前 7 天的记录时长持平':'记录时长较前 7 天'+(delta>0?'多 ':'少 ')+Math.abs(delta)+' 分钟')+'。';
      function strip(g){
        const keys=Object.keys(sports).filter(k=>g.rows.some(r=>r.sport===k));
        const pieces=keys.map(k=>{
          const part=g.rows.filter(r=>r.sport===k);
          const total=part.reduce((s,r)=>s+(r.duration_min||0),0);
          return {name:sports[k][0],color:sports[k][1],count:part.length,total};
        });
        const ratio=Math.max(0,g.minutes||0)/Math.max(1,c.minutes||0,p.minutes||0);
        return `<div class="jo-period"><div class="row"><small>${g.start} 至 ${g.end}</small><b>${time(g)}</b></div>
          <div class="jo-track"><div style="width:${100*ratio}%">${pieces.filter(s=>s.total>0).map(s=>`<i style="flex:${s.total};background:${s.color}"></i>`).join('')}</div></div>
          <div class="jo-sports">${pieces.map(s=>`<span style="color:${s.color}">${s.name} ${s.count} 次</span>`).join('')||'<small>暂无活动记录</small>'}</div></div>`;
      }
      host.innerHTML=`<div class="row"><button class="outline" id="joEarlier" ${hasPrev?'':'disabled'}>‹ 前 7 天</button>
        <b>${c.days} 个训练日 · ${c.rows.length} 次</b><button class="outline" id="joLater" ${offset?'':'disabled'}>后 7 天 ›</button></div>
        ${strip(c)}${strip(p)}
        <p class="note">${line}按档案时区汇总，未记录的日期不推断为休息日。</p>
        ${c.longest?`<button id="joLongest" class="notice"><small>这 7 天记录时长最长的一次</small>
          <b>${c.longest.date} · ${html(c.longest.sport_label)} · ${clock(c.longest.duration_min)} ${icon('chevron')}</b></button>`:''}
        <div class="buttons"><button class="link" id="joDates">在日历里看 ›</button></div>`;
      $('joEarlier').onclick=()=>{offset++;render()};
      $('joLater').onclick=()=>{offset--;render()};
      $('joDates').onclick=()=>{$('dialog').close();route('calendar',c.end)};
      if(c.longest)$('joLongest').onclick=()=>{$('dialog').close();route('analysis',c.longest.id)};
    }
    render();
  }
  return {welcome,connect,empty,focus,bind,recap,compareWeek};
})();
