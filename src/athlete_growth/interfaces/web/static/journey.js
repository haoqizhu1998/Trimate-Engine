/* Private first launch, device help, contextual actions and local command picker. */
window.Journey=(()=>{
  'use strict';
  // Decorative linework only. This scene contains no activity or location data.
  function artwork(){
    const trail='M65 485 C119 417 225 485 221 449 S128 406 191 380 S406 409 411 368 S291 337 307 315 Q315 303 350 281';
    const ridge='M-20 378 Q110 291 253 317 T543 277';
    const contours=Array.from({length:24},(_,i)=>
      `<path d="${ridge}" transform="translate(0 ${i*12})" opacity="${(.26-i*.009).toFixed(3)}"/>`).join('');
    return `<div class="jo-scene" aria-hidden="true"><svg viewBox="0 0 520 560" preserveAspectRatio="xMidYMid slice" focusable="false">
      <defs>
        <linearGradient id="joSky" x2="0" y2="1">
          <stop stop-color="#0d232d"/><stop offset=".4" stop-color="#267671"/><stop offset=".74" stop-color="#0c242b"/>
        </linearGradient>
        <radialGradient id="joSun"><stop stop-color="#ffd391" stop-opacity=".48"/><stop offset="1" stop-color="#f8cc83" stop-opacity="0"/></radialGradient>
        <linearGradient id="joRidge" x2=".4" y2="1"><stop stop-color="#154b48"/><stop offset="1" stop-color="#0c202a"/></linearGradient>
        <linearGradient id="joRoute" x2=".8" y2="0"><stop stop-color="#3d907d"/><stop offset=".44" stop-color="#69efc1"/><stop offset="1" stop-color="#d8fff0"/></linearGradient>
      </defs>
      <rect width="520" height="560" fill="url(#joSky)"/>
      <circle cx="347" cy="163" r="204" fill="url(#joSun)"/>
      <g stroke="#addec7" stroke-opacity=".28" stroke-width=".8">
        <circle cx="347" cy="163" r="109" stroke-dasharray="1 6"/><circle cx="347" cy="163" r="130"/>
        <path d="M347 25v16M209 163h16M469 163h16"/>
      </g>
      <circle cx="347" cy="163" r="57" fill="#ffd697"/>
      <path d="M0 166l56 15 90 -32 73 29 27 -8 90 30 92 -54 55 24 37 -19V560H0Z" fill="#3e8e82"/>
      <path d="M0 216L77 166l43 22 60 -31 38 43 22 -10 93 41 105 -36 82 32V560H0Z" fill="#23665f"/>
      <path d="M0 136L78 207l59 -8 112 94 119 -38 76 -41 76 -7V560H0Z" fill="#17454a"/>
      <path d="M199 318L386 223l55 -3 79 -57V560H0V324Z" fill="#14353e"/>
      <path d="M0 203q118 10 232 92t288 17V560H0Z" fill="#205657"/>
      <path d="${ridge}V575H-20Z" fill="url(#joRidge)"/>
      <g stroke="#61bfa5" stroke-width="1">${contours}</g>
      <path d="${trail}" stroke="#7af9c2" stroke-width="14" opacity=".09"/>
      <path d="${trail}" stroke="#7af9c2" stroke-width="6" opacity=".22"/>
      <path class="jo-track-line" d="${trail}" stroke="url(#joRoute)" stroke-width="3" pathLength="1"/>
      <circle cx="221" cy="449" r="4" stroke="#8ceec7" fill="#124538"/>
      <circle cx="411" cy="368" r="4" stroke="#8ceec7" fill="#124538"/>
      <circle cx="350" cy="281" r="19" fill="#92ffcf" opacity=".16"/>
      <circle cx="350" cy="281" r="9" fill="#123635" stroke="#b2fbdc" stroke-width="2"/>
      <circle cx="350" cy="281" r="4" fill="#b2fbdc"/>
    </svg></div>`;
  }

  function localZone(zone){
    try{
      const format=new Intl.DateTimeFormat('zh-CN',{timeZone:zone,timeZoneName:'long'});
      return format.formatToParts().find(p=>p.type==='timeZoneName')?.value||zone;
    }catch{return ''}
  }

  function welcome(){
    document.body.dataset.view='welcome';
    $('main').innerHTML=`<div class="jo-welcome">
      <section>
        <div class="jo-logo"><svg aria-hidden="true" viewBox="0 0 44 36"><path d="M2 4h39L22 34l-7-11M8 14h15l-5 8"/></svg>Trimate</div>
        <form id="joSetup">
          <h1><label for="joName">你好，怎么称呼你？</label></h1>
          <p>用日历回顾每一次训练，在地图上点亮跑过的新路。</p>
          <input type="text" required id="joName" maxlength="48" autocomplete="nickname" placeholder="输入你的昵称">
          <details id="joClock"><summary><span id="joLocal"></span><span>更改时区</span></summary>
            <label class="field">训练日期按此时区计算<input id="joZone" maxlength="80" list="joZones" autocomplete="off"></label>
            <datalist id="joZones"></datalist>
          </details>
          <button class="primary" type="submit">继续 ${icon('chevron')}</button>
        </form>
        <div id="joConfirm" hidden>
          <h1 tabindex="-1">确认你的训练档案</h1>
          <p>确认后在这台电脑上创建档案。设备可以稍后连接。</p>
          <dl><div><dt>昵称</dt><dd id="joWho"></dd></div><div><dt>时区</dt><dd id="joWhere"></dd></div><div><dt>单位</dt><dd>公制（公里、千克）</dd></div></dl>
          <div class="buttons"><button class="outline" id="joEdit">修改</button><button class="primary" id="joCreate">确认创建</button></div>
        </div>
        <p id="joError" class="danger" role="alert"></p>
        <button class="link" id="joRecover" hidden>重新读取档案 ${icon('chevron')}</button>
        <small class="jo-privacy"><svg aria-hidden="true" viewBox="0 0 24 24"><rect x="5" y="10" width="14" height="11" rx="3"/><path d="M8 10V7a4 4 0 018 0v3m-4 4v3"/></svg>数据保存在本机，无需注册</small>
      </section>${artwork()}</div>`;
    const form=$('joSetup'),check=$('joConfirm'),error=$('joError'),zone=$('joZone'),name=$('joName');
    const detected=Intl.DateTimeFormat().resolvedOptions().timeZone;
    zone.value=detected||'Asia/Shanghai';
    const zones=Intl.supportedValuesOf?.('timeZone')||[];
    for(const z of new Set([zone.value,'Asia/Shanghai','Asia/Hong_Kong','UTC',...zones])){
      $('joZones').append(new Option(z,z));
    }
    zone.oninput=()=>{
      const tz=zone.value.trim(),label=tz&&localZone(tz);
      $('joLocal').textContent=label?(tz===detected?'本机时间 · ':'')+label:'请选择时区';
    };
    zone.oninput();
    let fields;
    form.onsubmit=e=>{
      e.preventDefault();
      const nickname=name.value.trim(),timezone=zone.value.trim();
      if(!nickname){error.textContent='请填写一个昵称。';name.focus();return}
      const label=localZone(timezone);
      if(!timezone||!label){
        error.textContent='请选择有效的时区，例如 Asia/Shanghai。';
        $('joClock').open=true;zone.focus();return;
      }
      fields={name:nickname,timezone};
      error.textContent='';
      $('joWho').textContent=nickname;
      $('joWhere').textContent=label+' · '+timezone;
      check.hidden=false;form.hidden=true;check.querySelector('h1').focus();
    };
    const create=$('joCreate'),edit=$('joEdit'),recover=$('joRecover');
    edit.onclick=()=>{
      check.hidden=true;form.hidden=false;
      error.textContent='';name.focus();
    };
    recover.onclick=refresh;
    create.onclick=async()=>{
      if(!fields||create.disabled||check.hidden)return;
      create.disabled=edit.disabled=true;
      create.textContent='正在创建…';
      try{
        await api('setup',{...fields,consent:true});
        await refresh();
      }catch(e){
        error.textContent=e.message;
        recover.hidden=false;
        create.textContent='确认创建';edit.disabled=false;
      }
    };
    form.addEventListener('input',()=>{error.textContent='';create.disabled=false;recover.hidden=true});
  }
  const sources={
    'garmin-cn':['佳明中国区','用中国区账号登录后，导入近 7 天记录。有定位的跑步还会点亮地图。'],
    'garmin-global':['佳明国际区','用国际区的 Personal API Key 连接。连接成功会启用同步设置，再导入近 7 天记录。'],
    coros:['高驰 COROS','目前是试验功能。授权后可导入近 7 天记录。如果没有活动编号，可改用文件导入。'],
    suunto:['松拓 Suunto','在电脑安装并登录 suuntool，再回来选择要导入的日期。'],
    zepp:['华米 / Amazfit','在 Mac 上打开 ZeppBridge 并授权读取运动数据，再选择日期。'],
    'huawei-health':['华为运动健康','先在电脑配置并授权 Huawei Health MCP，仅允许本机访问，再回来选择日期。'],
    'apple-health':['苹果健康','需要 iPhone 和 Mac。先在 iPhone 授权 health-hub 采集，等 Mac 收到数据后再连接。'],
    file:['从文件导入','支持 FIT、TCX、CSV、JSON 训练文件和苹果健康导出的 ZIP 或 XML。导入文件不会开启自动同步。']
  };
  function sourceSteps(key,day){
    const start=new Date(Date.parse(day)-6*86400000).toISOString().slice(0,10);
    const sync=['导入近 7 天记录',`sync --source ${key} --start ${start} --end ${day}`];
    return ({
      'garmin-cn':[['按提示输入账号、密码和验证码','garmin-cn-login'],sync],
      'garmin-global':[['按提示输入个人密钥','garmin-global-connect'],sync],
      coros:[['安装高驰授权助手','coros-helper-install'],['在浏览器中授权','coros-login-start'],
        ['授权后完成连接','coros-login-finish'],sync],
      suunto:[['登录松拓','suuntool login']],
      'apple-health':[['在命令末尾加空格，拖入 health-hub 的数据库文件，再按回车','apple-health-hub-connect']],
      file:[['FIT、TCX、CSV 或 JSON 训练文件','import-file'],
        ['苹果健康导出的 ZIP 或 XML','import-file --source apple-health']]
    })[key]||[];
  }
  function connect(initial,personal){
    const go=(id,prefill)=>{$('dialog').close();openTool(id,prefill)};
    const refreshHere=()=>{$('dialog').close();refresh()};
    const isWin=/Win/.test(navigator.platform),isMac=/Mac/.test(navigator.platform);
    modal('连接设备',`<div id="joSource"></div>`);
    const root=$('joSource');
    function list(){
      $('dialogTitle').textContent='你用什么记录训练？';
      const pairs=Object.entries(sources);
      root.innerHTML=`<div class="jo-brands">${pairs.map(([key,[label]])=>
        `<button class="outline" data-brand="${key}">${label}${icon('chevron')}</button>`).join('')}</div>
        <div class="jo-between"><button class="link" id="joCheck">检查连接状态</button>
        <button class="link" id="joManual">没有设备，手动记录</button></div>`;
      root.querySelectorAll('[data-brand]').forEach(b=>b.onclick=()=>guide(b.dataset.brand));
      $('joCheck').onclick=()=>go('get_device_connection_status');
      $('joManual').onclick=()=>go('preview_training_memory',{kind:'activity'});
    }
    function guide(key){
      const [label,desc]=sources[key];
      const steps=sourceSteps(key,data.date);
      const query=['zepp','suunto','apple-health','huawei-health'].includes(key);
      const policy=['garmin-cn','coros','zepp'].includes(key);
      const prefix=isWin?'& "$env:LOCALAPPDATA\\AthleteGrowth\\venv\\Scripts\\athlete-growth.exe"':
        isMac?'"$HOME/.local/share/athlete-growth/venv/bin/athlete-growth"':'athlete-growth';
      const command=([hint,cmd],i)=>{
        const text=cmd.startsWith('suuntool ')?cmd:prefix+' '+cmd;
        return `<div class="jo-command"><div class="jo-between"><b>${i===undefined||key==='file'?'':i+1+'. '}${hint}</b>
          <button class="link" data-copy>复制</button></div><pre tabindex="0">${html(text)}</pre></div>`;
      };
      const terminal=isWin?'PowerShell':'终端';
      $('dialogTitle').textContent=label;
      root.innerHTML=`<div class="jo-guide">
        <button id="joChoose" class="link">‹ 换一个来源</button>
        <p>${desc}</p>
        <div id="joReady" hidden><p>已启用同步。下一步可核对所有已启用的设备，再决定是否同步。</p>
          <button class="primary" id="joSyncNow">核对并同步</button></div>
        ${steps.length?`<details id="joHelp" ${key==='file'?'open':''}><summary>${key==='file'?'怎样导入文件？':'第一次连接？查看步骤'}</summary>
          <p>新开一个${terminal}窗口，${key==='file'?'按文件类型只复制一条命令。粘贴后加一个空格，拖入文件，再按回车。':
            (steps.length>1?'依次执行下面的命令。':'复制并粘贴下面的命令。')+'密码和密钥仅在本机授权时输入。'}</p>
          ${steps.map(command).join('')}</details>`:''}
        ${policy?`<details><summary>可选 · 开启定期同步</summary>
          <p>首次导入成功后，在${terminal}执行下方命令将同步设为每 30 分钟回查 3 天。已设置的间隔也会被更新。自动运行还需安装本机后台任务。</p>
          ${command(['设置同步间隔','automation-configure --source '+key])}</details>`:''}
        ${steps.length||policy?`<small>命令按默认安装位置生成。自定义安装或数据目录时，请先核对路径和档案。</small>`:''}
        <div class="jo-between">
          ${key==='file'?'':`<button class="link" id="joCheck">检查连接状态</button>`}
          <button class="${steps.length&&key!=='file'?'link':'primary'}" id="joImport">${query?'已授权，选择日期':'已导入，刷新记录'}</button>
        </div></div>`;
      $('joChoose').onclick=list;
      if($('joCheck'))$('joCheck').onclick=()=>go('get_device_connection_status');
      $('joImport').onclick=query?()=>go('query_device_source',{source:key}):refreshHere;
      const ready=$('joReady');
      $('joSyncNow').onclick=()=>go('run_sync_now');
      if(key!=='file'){
        personal??=api('personal');
        personal.then(p=>{
          if(!ready.isConnected)return;
          const item=p.devices.find(d=>d.source===key);
          ready.hidden=!item?.policy?.enabled;
          if(steps.length&&ready.hidden&&!item?.count&&!item?.last_run&&!item?.last_query){
            $('joHelp').open=true;
          }
        }).catch(()=>{});
      }
      root.querySelectorAll('[data-copy]').forEach(b=>{
        b.onclick=async()=>{
          const pre=b.closest('.jo-command').querySelector('pre');
          try{await navigator.clipboard.writeText(pre.textContent);b.textContent='已复制'}
          catch{pre.focus();window.getSelection()?.selectAllChildren(pre);b.textContent='请手动复制'}
        };
      });
      $('dialog').scrollTop=0;
    }
    if(Object.hasOwn(sources,initial))guide(initial);else list();
  }

  function empty(root,d,s){
    root.innerHTML=`<section class="jo-empty">
      <div class="jo-start"><span class="jo-date">${html(d.date)}</span>
        <h1>记下第一条训练</h1>
        <p>同步运动手表，回看最近的表现。没戴表？手动记下这次训练就好。</p>
        <div class="st-actions">
          <button id="joConnect" class="primary">连接运动设备 ${icon('chevron')}</button>
          <button class="outline" data-job="preview_training_memory" data-kind="activity">手动记录训练</button>
        </div>
        <div class="jo-pair"><button class="link" id="joFile">从文件导入</button>
          <button class="link" hidden id="joSync">连接其他设备</button></div>
      </div>${artwork()}</section>
      <div class="jo-first">
        <button data-job="${d.today.check_in?'get_recent_check_ins':'preview_check_in'}">${icon('heart')}${d.today.check_in?'查看今天的体感':'记录今天的体感'}</button>
        <button data-job="propose_goal">${icon('star')}设定训练目标</button>
      </div><section id="joEarlyHealth" hidden><div class="row"><h2>已记录的身体数据</h2><button class="link" data-jump="health">查看趋势 ›</button></div><div id="stTiles" class="st-tiles"></div></section>`;
    const start=$('joConnect'),sync=$('joSync');
    start.onclick=()=>connect(null,s.personal);
    $('joFile').onclick=()=>connect('file',s.personal);
    s.personal?.then(p=>{
      if(!start.isConnected||!p.devices.some(item=>item.policy?.enabled))return;
      start.textContent='核对并同步';
      start.onclick=null;start.dataset.job='run_sync_now';
      sync.hidden=false;sync.onclick=()=>connect(null,s.personal);
    }).catch(()=>{});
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
      ...[['城市迷雾','fog'],['跑步足迹','routes'],['热力图','heat']].map(([label,k])=>({label,hint:'探索地图',run:()=>route('explore','',{mode:k})}))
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
