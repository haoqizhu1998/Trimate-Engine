// Render the same Today component as the browser, with no live profile or network.
const test=require('node:test');
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const {runInNewContext}=require('node:vm');

const date='2026-06-03';
const run={id:'latest',date,time:'07:00',sport:'running',sport_label:'跑步',name:'晨跑',
  sources:['garmin-cn'],distance_m:8000,duration_min:40,pace_min_per_km:5};

function fixture(){
  const elements={},routes=[];
  const el=id=>elements[id]??={replaceChildren(node){this.child=node}};
  const context={window:{},document:{getElementById:el,createElement:()=>({isConnected:true})}};
  for(const name of ['journey','studio']){
    runInNewContext(readFileSync(join(__dirname,'../../src/athlete_growth/interfaces/web/static',name+'.js'),'utf8'),context);
    Object.assign(context,context.window);
  }
  return {context,el,routes};
}

function render({rows=[run],plans=[],check_in=false,risk='unknown',failed=false}={}){
  const {context,el,routes}=fixture();
  context.TrimateStudio.render('today',{
    activities:rows,date,timezone:'Asia/Shanghai',plans,
    today:{check_in,risk,actions:[]},sync:{status:failed?'failed':'completed'}
  },{api:async()=>({profile:{display_name:""},days:[]}),route:(...args)=>routes.push(args)});
  const html=el('main').child.innerHTML;
  const feature=html.match(/<section class="tm-feature[^]*?<\/section>/)?.[0]||'';
  return {html,feature,el,routes};
}

test('today links only the latest session to its recap and map without assuming plan completion',()=>{
  const {feature,el,routes,html}=render({rows:[run,{...run,id:'earlier',time:'05:30'}],plans:[{status:'approved'}],failed:true});
  assert.match(feature,/第 2 次训练/);
  assert.match(feature,/data-session="latest"[^>]*>查看训练复盘/);
  assert.match(feature,/核对课表/);
  assert.match(html,/上次同步未完成/);
  el('quickMap').onclick();
  assert.equal(routes[0][0],'explore');
  assert.equal(routes[0][1],'latest');
  assert.equal(routes[0][2].mode,'fog');
  assert.match(html,/data-jump="calendar" data-day="2026-06-03"/);
});

test('do not offer a route for manual, indoor or non-running records, or turn missing values into zero',()=>{
  for(const change of [{sources:['manual']},{sport_type:'indoor_running'},{sport:'swimming'}]){
    const {feature}=render({rows:[{...run,...change,name:'<test>',distance_m:null,pace_min_per_km:null}]});
    assert.doesNotMatch(feature,/quickMap|平均配速|距离|<test>/);
    assert.match(feature,/&lt;test&gt;/);
    assert.match(feature,/data-kind="body_status"/);
  }
});

test('an unchecked athlete sees the pending plan first and a recorded check-in unlocks the next question',()=>{
  const rows=[{...run,date:'2026-06-02'}],plans=[
    {sport:'cycling',status:'skipped'},{sport:'swimming',duration_min:30,status:'approved'}];
  const {feature}=render({rows,plans});
  assert.match(feature,/游泳 30 分/);
  assert.match(feature,/preview_check_in/);
  assert.doesNotMatch(feature,/骑行|quickMap/);
  const next=render({rows,plans,check_in:true}).feature;
  assert.match(next,/preview_training_decision/);
  assert.doesNotMatch(next,/preview_check_in/);
  assert.match(render({rows:[],plans}).feature,/游泳 30 分/);
});

test('safety actions take priority even after a workout',()=>{
  for(const risk of ['high','moderate']){
    const {feature,html}=render({risk});
    assert.match(feature,/get_today_report/);
    assert.doesNotMatch(feature,/quickMap|preview_training_decision|查看训练复盘/);
    assert.match(html,/data-session="latest"/);
  }
});

test('devices offer connection before sync, and past data alone never implies authorization',async()=>{
  for(const status of ['empty','historical','enabled']){
    const {context,el}=fixture();
    const personal={
      profile:{display_name:'Demo',timezone:'Asia/Shanghai'},inventory:[],
      devices:[{source:'garmin-cn',label:'佳明中国区',hardware:[],count:status==='empty'?0:1,
        policy:status==='enabled'?{enabled:true}:null}]
    };
    context.TrimateStudio.render('devices',{activities:[]},{api:async()=>personal});
    await new Promise(resolve=>setImmediate(resolve));
    const markup=el('main').child.innerHTML;
    assert.match(markup,/data-connect="choose"/);
    assert.equal(markup.includes('data-job="run_sync_now"'),status==='enabled');
    if(status==='empty')assert.match(markup,/没有设备，手动记录/);
    else assert.match(markup,/我的数据来源/);
  }
});
