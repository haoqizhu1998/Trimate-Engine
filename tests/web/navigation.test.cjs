// Synthetic contract test for background refresh in a tab containing unsaved input.
const {readFileSync}=require('node:fs');
const test=require('node:test');
const assert=require('node:assert/strict');
const {runInNewContext}=require('node:vm');
const code=readFileSync(require('node:path').join(__dirname,'../../src/athlete_growth/interfaces/web/static/app.js'),'utf8');

async function start(){
  const records={},history=[],label={textContent:'今日概览'},actions=[];
  const element=id=>records[id]??=( {
    hidden:true,textContent:'',title:'',dataset:{},classList:{add(){},remove(){}},
    replaceChildren(){},querySelector:()=>label
  });
  const push=(state,title,url)=>history.push({state,title,url});
  const update=id=>({revision:id,activities:[{id,sport_label:'跑步',distance_m:3100,date:'2026-08-20'}],sync:{status:'completed'}});
  let dashboard=update('original'),poll,failOnce=false;
  const context={
    document:{getElementById:element,body:{dataset:{}},querySelectorAll:()=>[],querySelector:()=>label,addEventListener(){}},
    window:{addEventListener(){},scrollTo(){}},history:{replaceState:push,pushState:push},
    location:{hash:''},sessionStorage:{getItem:()=>''},Journey:{bind(){}},
    TrimateMap:{close(){}},TrimateStudio:{clear(){},render(){},devicesByActivity:async()=>new Map()},
    setInterval:fn=>poll=fn,renderWorkbench:()=>{element('main').innerHTML='unsaved'},
    renderHistory:(data,{id})=>actions.push(id),
    fetch:async(url,req)=>{
      assert.equal(req.method,'GET');
      if(url==='/api/dashboard'&&failOnce){failOnce=false;throw Error('offline')}
      const out={'/api/status':{},'/api/catalog':[],'/api/revision':{revision:dashboard.revision},'/api/dashboard':dashboard};
      assert.ok(Object.hasOwn(out,url));
      return {ok:true,json:()=>out[url]};
    }
  };
  await runInNewContext(code,context);
  return {context,element,label,history,actions,poll,ingest(id,offline=false){
    dashboard=update(id);failOnce=offline;
  }};
}

test('polling preserves the open form and navigation state never serializes the athlete',async()=>{
  const {context,element,label,history,actions,poll,ingest}=await start();
  context.route('tools','preview_training_memory',{kind:'body_status'});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(element('main').innerHTML,'unsaved');
  ingest('new-workout');
  await poll();
  assert.equal(element('main').innerHTML,'unsaved');
  assert.equal(element('joChanged').hidden,false);
  assert.match(label.textContent,/3.10 km/);
  element('joOpen').onclick();
  await new Promise(resolve=>setImmediate(resolve));
  assert.deepEqual(actions,['new-workout']);
  assert.equal(element('joChanged').hidden,true);
  assert.equal(history.length,3);
  assert.doesNotMatch(JSON.stringify(history),/new-workout|body_status|training_memory/);
});

for(const offline of [false,true]){
  test('first map load reconciles a new run'+(offline?' after a failed dashboard request':''),async()=>{
    const {context,element,actions,poll,ingest}=await start();
    const source=readFileSync(require('node:path').join(__dirname,'../../src/athlete_growth/interfaces/web/static/explorer.js'),'utf8');
    // Stub only canvas drawing. Keep the real map loader, selection and dashboard check.
    const canvas={isConnected:true};
    let renders=0;
    Object.assign(context,{
      clearInterval(){},cancelAnimationFrame(){},requestAnimationFrame:()=>1,
      drawMap:()=>{renders++;return canvas}
    });
    context.document.removeEventListener=()=>{};
    runInNewContext(source.replace('function render(latest=false){',`
      function render(){
        cv=drawMap();rows=runs;step=1;
        el('mapDetail').hidden=!bridge.canOpen(rows[0].id);
        el('mapDetail').onclick=()=>bridge.open(rows[0].id);
      }
      function unusedRender(latest=false){`),context);
    context.TrimateMap=context.window.TrimateMap;
    const fetch=context.fetch;
    const tracks={version:'gps-1',runs:[{id:'fresh',date:'2026-08-20',segments:[[[0,0],[0.001,0]]]}]};
    context.fetch=async(url,req)=>{
      if(url==='/api/basemap')return {ok:true,json:()=>({})};
      if(url.startsWith('/api/tracks'))return {ok:true,json:()=>tracks};
      return fetch(url,req);
    };
    ingest('fresh',offline);
    context.route('explore');
    await new Promise(resolve=>setImmediate(resolve));
    if(offline){
      assert.equal(element('mapDetail').hidden,true);
      await poll();
    }
    assert.equal(element('mapDetail').hidden,false);
    await poll();
    assert.equal(renders,1);
    element('mapDetail').onclick();
    await new Promise(resolve=>setImmediate(resolve));
    assert.deepEqual(actions,['fresh']);
  });
}
