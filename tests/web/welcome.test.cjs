// Exercise first launch and connection routing with synthetic data only.
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const test=require('node:test');
const {runInNewContext}=require('node:vm');
const code=readFileSync(join(__dirname,'../../src/athlete_growth/interfaces/web/static/journey.js'),'utf8');

function fixture(platform='MacIntel'){
  const elements={},requests=[],tasks=[];
  let refreshed=0;
  const el=id=>elements[id]??={
    dataset:{},value:'',isConnected:true,focus(){},append(){},addEventListener(){},
    querySelector:el,querySelectorAll:()=>[],close(){}
  };
  const options={
    window:{},navigator:{platform},Option:class{},document:{body:{dataset:{}}},
    html:v=>String(v),icon:()=>'',data:{date:'2026-01-04'},$:el,
    api:async(path,payload)=>{requests.push([path,payload]);return {devices:[]}},
    openTool:(name,params)=>tasks.push([name,params]),refresh:()=>refreshed++,modal:()=>{}
  };
  runInNewContext(code,options);
  const submit=()=>el('joSetup').onsubmit({preventDefault(){}});
  return {el,submit,requests,tasks,app:options.window.Journey,refreshed:()=>refreshed};
}

test('timezone is detected, an invalid zone stays editable, and only confirmed setup writes',async()=>{
  const {el,app,submit,requests,refreshed}=fixture();
  app.welcome();
  assert.equal(el('joZone').value,Intl.DateTimeFormat().resolvedOptions().timeZone);
  el('joName').value='  <nickname>   ';
  el('joZone').value='Mars/Unknown';
  submit();
  assert.equal(el('joClock').open,true);
  assert.match(el('joError').textContent,/时区/);
  el('joZone').value='Asia/Shanghai';
  submit();
  assert.equal(el('joWho').textContent,'<nickname>');
  assert.equal(el('joConfirm').hidden,false);
  el('joEdit').onclick();
  assert.equal(el('joSetup').hidden,false);
  assert.equal(requests.length,0);
  el('joName').value='  Rider  ';
  submit();
  await Promise.all([el('joCreate').onclick(),el('joCreate').onclick()]);
  assert.deepEqual(JSON.parse(JSON.stringify(requests)),[
    ['setup',{name:'Rider',timezone:'Asia/Shanghai',consent:true}]
  ]);
  assert.equal(refreshed(),1);
});

test('empty dashboard offers a real activity form; an enabled policy leads to review only',async()=>{
  const {app,el,tasks,requests}=fixture();
  const root=el('main');
  app.empty(root,{today:{},date:'2026-01-04'},{
    personal:Promise.resolve({devices:[{policy:{enabled:true}}]})
  });
  assert.match(root.innerHTML,/data-job="preview_training_memory" data-kind="activity"/);
  await Promise.resolve();
  assert.equal(el('joConnect').dataset.job,'run_sync_now');
  assert.deepEqual([tasks,requests],[[],[]]);
});

test('Garmin guide is local, uses the installed CLI and includes both ends of seven days',async()=>{
  for(const [platform,path] of [['MacIntel',/venv\/bin\/athlete-growth/],['Win32',/venv\\Scripts\\athlete-growth\.exe/]]){
    const {app,el,requests,tasks}=fixture(platform);
    const personal=Promise.resolve({devices:[{source:'garmin-cn',policy:{enabled:true}}]});
    app.connect('garmin-cn',personal);
    await personal;
    const guide=el('joSource').innerHTML;
    assert.match(guide,path);
    assert.match(guide,/garmin-cn-login/);
    assert.match(guide,/--source garmin-cn --start 2025-12-29 --end 2026-01-04/);
    assert.equal(el('joReady').hidden,false);
    assert.deepEqual([requests,tasks],[[],[]]);
    el('joSyncNow').onclick();
    assert.equal(tasks[0][0],'run_sync_now');
    assert.equal(tasks[0][1],undefined);
  }
});

test('only on-demand sources go to date selection and file refresh never imports',async()=>{
  const {app,el,requests,tasks,refreshed}=fixture();
  const personal=Promise.resolve({devices:[]});
  for(const source of ['zepp','suunto','huawei-health','apple-health']){
    app.connect(source,personal);
    await personal;
    assert.equal(el('joReady').hidden,true);
    el('joImport').onclick();
    const [tool,params]=tasks.pop();
    assert.equal(tool,'query_device_source');
    assert.equal(params.source,source);
  }
  app.connect('file');
  assert.match(el('joSource').innerHTML,/import-file/);
  el('joImport').onclick();
  assert.equal(refreshed(),1);
  assert.deepEqual([requests,tasks],[[],[]]);
});

test('file guide offers separate copyable commands for workout files and Apple Health XML or ZIP',()=>{
  for(const [platform,cli] of [
    ['MacIntel','"$HOME/.local/share/athlete-growth/venv/bin/athlete-growth"'],
    ['Win32','& "$env:LOCALAPPDATA\\AthleteGrowth\\venv\\Scripts\\athlete-growth.exe"']
  ]){
    const {app,el,requests,tasks}=fixture(platform);
    app.connect('file');
    const guide=el('joSource').innerHTML;
    assert.match(guide,/只复制一条/);
    assert.doesNotMatch(guide,/依次执行/);
    assert.match(guide,/苹果健康导出的 ZIP 或 XML<\/b>/);
    const commands=Array.from(guide.matchAll(/<pre tabindex="0">([^<]+)<\/pre>/g),m=>m[1]);
    assert.deepEqual(commands,[cli+' import-file',cli+' import-file --source apple-health']);
    assert.deepEqual([requests,tasks],[[],[]]);
  }
});

test('a first connection shows the local authorization steps without starting a sync',async()=>{
  const {app,el,requests,tasks}=fixture();
  const personal=Promise.resolve({devices:[{source:'garmin-cn',count:0}]});
  app.connect('garmin-cn',personal);
  await personal;
  assert.equal(el('joHelp').open,true);
  assert.equal(el('joReady').hidden,true);
  assert.deepEqual([requests,tasks],[[],[]]);
});
