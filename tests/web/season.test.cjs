// Exercise the same page controller as the desktop, with synthetic records only.
const {readFileSync,existsSync}=require('node:fs');
const {join}=require('node:path');
const test=require('node:test');
const assert=require('node:assert/strict');
const {runInNewContext}=require('node:vm');
const base=join(__dirname,'../../src/athlete_growth/interfaces/web/static');
const file=join(base,'season.js');
const code=existsSync(file)?readFileSync(file,'utf8'):'';
const date=i=>new Date(Date.UTC(2027,0,4+i)).toISOString().slice(0,10);
const plan=()=>{
  const weeks=Array.from({length:16},(_,w)=>({
    index:w+1,start:date(7*w),phase:'基础期',reason:'保留恢复日',
    sessions:Array.from({length:7},(_,d)=>{
      const n=7*w+d;
      return {id:'id-'+n,date:date(n),sport:'running',kind:'quality',title:'训练第'+(n+1)+'天',
        duration_min:50,distance_m:8000,reps:6,detail:'6 组，每组间歇 90 秒',effort:'可控',reason:'观察后程',locked:false};
    })
  }));
  return {today:date(0),revision:'r1',version:1,settings:{start:date(0),weeks:16,focus:'running',mode:'build',
    sports:['running'],days:[0,2,6],quality_day:2,long_day:6,weather:'normal',auto_ease:false,
    events:[],blocked_dates:[],indoor_bike:false},
    weeks,initial:structuredClone(weeks),warnings:[],feedback:[],activities:[],analysis:{
      summary:['每周跑步三次'],events:[],progress:['已完成两次长跑']
    },changes:[],suggestions:[],blocked:false};
};
function page(snapshot,handler,restored={}){
  const calls=[],root={querySelector:()=>null,querySelectorAll:()=>[],setAttribute(){},removeAttribute(){}};
  const main={querySelector:()=>root};
  let active=true;
  const context={window:{},document:{getElementById:id=>id==='main'?main:root},
    FormData:class {constructor(form){return form.fields}},structuredClone};
  runInNewContext(code,context);
  const api=async(path,body)=>{
    assert.equal(path,'season');
    calls.push(structuredClone(body));
    return handler?handler(body,calls.length):snapshot;
  };
  const render=()=>context.window.renderSeason({api,state:restored,isCurrent:()=>active});
  const click=(act,val='')=>root.onclick({target:{closest:()=>({dataset:{act,val:String(val)}})}});
  const submit=values=>root.onsubmit({preventDefault(){},target:{fields:new URLSearchParams(values)}});
  return {root,calls,render,click,submit,leave(){active=false}};
}

test('desktop exposes the coach inside Calendar while keeping the original pages',()=>{
  const index=readFileSync(join(base,'index.html'),'utf8');
  const app=readFileSync(join(base,'app.js'),'utf8');
  assert.ok(index.includes('/season.js')&&index.includes('/season.css')&&index.includes('data-page="season"'));
  assert.ok(app.includes("['season','耐力教练']")&&app.includes('renderSeason('));
  for(const old of ['calendar','progress'])assert.ok(index.includes('data-page="'+old+'"'));
});

test('all 112 days are reachable, keyboard navigation state stays in the page and content is escaped',async()=>{
  const model=plan(),state={};
  model.weeks[0].sessions[0].reason='<img src=x onerror=alert(1)>';
  model.weeks[15].sessions[6].duration_min=35;
  const p=page(model,null,state);
  await p.render();
  assert.match(p.root.innerHTML,/&lt;img/);
  assert.doesNotMatch(p.root.innerHTML,/<img/);
  assert.match(p.root.innerHTML,/每周跑步三次/);
  assert.match(p.root.innerHTML,/已完成两次长跑/);
  for(let week=0;week<16;week++){
    await p.click('week',week);
    for(let d=0;d<7;d++)assert.ok(p.root.innerHTML.includes('训练第'+(week*7+d+1)+'天'));
  }
  await p.click('day',date(111));
  const reopened=page(model,null,state);
  await reopened.render();
  assert.match(reopened.root.innerHTML,/35 分钟/);
  assert.match(reopened.root.innerHTML,/50 分钟/);
  assert.match(reopened.root.innerHTML,/暂无活动/);
  assert.doesNotMatch(reopened.root.innerHTML,/data-act="feedback"/);
  assert.deepEqual(p.calls,[undefined]);
});

test('no plan, add a race, preview split locks and cancel without writes, then confirm exact snapshot once',async()=>{
  const model=plan();
  const empty={...model,version:0,initial:[],weeks:[]};
  const p=page(empty,(body)=>!body?empty:body.confirm_hash?{...model,version:1,revision:'r2'}:
    {...model,settings:body.settings,preview_hash:'hash',version:1,message:'生成草案'});
  await p.render();
  await p.click('add-event');
  assert.match(p.root.innerHTML,/换项/);
  const values=[['start',date(0)],['weeks',16],['focus','running'],['mode','race'],
    ['sports','running'],['sports','swimming'],['sports','cycling'],['days',0],['days',2],['days',6],
    ['quality_day',2],['long_day',6],['weather','hot'],['auto_ease','on'],['indoor_bike','on'],
    ['blocked_dates',date(6)],['e0_name','模拟铁三'],['e0_date',date(111)],['e0_sport','triathlon'],
    ['e0_role','primary'],['e0_distance_km',113],['e0_target_min',300],['e0_prior_min',''],
    ['e0_swimming',35.5],['e0_t1',4],['e0_cycling',''],['e0_t2',3],['e0_running','']];
  await p.submit(values);
  assert.equal(p.calls.length,2);
  const body=p.calls[1];
  assert.equal(body.action,'generate');
  assert.equal(body.revision,'r1');
  assert.equal(body.confirm_hash,undefined);
  assert.deepEqual(body.settings.events[0].splits,{swimming:35.5,t1:4,t2:3});
  assert.equal(body.settings.events[0].prior_min,null);
  assert.deepEqual(body.settings.days,[0,2,6]);
  assert.equal(body.settings.auto_ease,true);
  assert.match(p.root.innerHTML,/确认保存/);
  await p.click('cancel-preview');
  assert.match(p.root.innerHTML,/模拟铁三/);
  assert.equal(p.calls.length,2);
  await p.submit(values);
  await p.click('confirm');
  assert.deepEqual(p.calls[3],{...body,confirm_hash:'hash'});
  assert.doesNotMatch(p.root.innerHTML,/data-act="confirm"/);
});

test('feedback can be skipped and only a compatible, unassigned activity can be linked',async()=>{
  const model=plan();
  model.feedback=[{id:'id-other',activity_id:'bound'}];
  model.activities=['eligible','bound','future','other','old'].map(id=>({
    id,date:date(id==='future'?1:id==='old'?-2:0),sport:id==='other'?'cycling':'running',duration_min:25
  }));
  const p=page(model,b=>b?{...model,preview_hash:'f1',feedback:[{...b,planned:6}]}:model);
  await p.render();
  await p.click('feedback');
  assert.match(p.root.innerHTML,/value="eligible"/);
  assert.doesNotMatch(p.root.innerHTML.split('name="activity_id"').pop(),/value="(bound|future|other|old)"/);
  await p.click('cancel');
  assert.equal(p.calls.length,1);
  await p.click('feedback');
  await p.submit({completed:'3',reason:'fatigue',effort:'hard',activity_id:'eligible'});
  assert.deepEqual(p.calls[1],{action:'feedback',revision:'r1',id:'id-0',completed:3,reason:'fatigue',effort:'hard',activity_id:'eligible'});
  assert.match(p.root.innerHTML,/3\s*\/\s*6/);
  assert.match(p.root.innerHTML,/疲劳/);
});

test('manual changes lock by default, preserve the draft on rejection, and respect blocking',async()=>{
  const model=plan();
  const p=page(model,(b,n)=>{
    if(!b)return model;
    if(n===2)throw Error('请检查日期');
    return {...model,blocked:true,preview_hash:'stale'};
  });
  await p.render();
  await p.click('day',date(1));
  await p.click('edit');
  assert.match(p.root.innerHTML,/name="locked"[^>]*checked/);
  const patch={title:'调整后的训练',sport:'running',date:date(1),distance_m:6000,duration_min:35,detail:'放松跑',locked:'on'};
  await p.submit(patch);
  assert.equal(p.calls[1].id,'id-1');
  assert.equal(p.calls[1].patch.locked,true);
  assert.match(p.root.innerHTML,/请检查日期/);
  assert.match(p.root.innerHTML,/调整后的训练/);
  await p.submit(patch);
  assert.doesNotMatch(p.root.innerHTML,/data-act="confirm"/);
});

test('accept and undo both require preview. Failed confirmation reads the current version before retry',async()=>{
  const model=plan();
  model.changes=[{id:'u',description:'减量 5 分钟',undoable:true}];
  model.suggestions=[{id:'s',description:'调整长跑'}];
  const p=page(model,b=>{
    if(!b)return model;
    if(b.confirm_hash)throw Error('连接中断');
    return {...model,preview_hash:'h'};
  });
  await p.render();
  await p.click('accept','s');
  await p.click('cancel-preview');
  await p.click('undo','u');
  await p.click('confirm');
  assert.deepEqual(p.calls,[undefined,{action:'accept',id:'s',revision:'r1'},
    {action:'undo',id:'u',revision:'r1'},{action:'undo',id:'u',revision:'r1',confirm_hash:'h'},undefined]);
  assert.doesNotMatch(p.root.innerHTML,/data-act="confirm"/);
  assert.match(p.root.innerHTML,/连接中断/);
});

test('the old route cannot paint a late failure over the next one',async()=>{
  let reject;
  const p=page(plan(),()=>new Promise((_,fail)=>reject=fail));
  const pending=p.render();
  p.leave();
  p.root.innerHTML='另一页';
  reject(Error('过期错误'));
  await pending;
  assert.equal(p.root.innerHTML,'另一页');
});

test('add and replan are scoped to the selected day and week, same-day sessions stay selectable',async()=>{
  const model=plan(),extra={...model.weeks[1].sessions[0],id:'extra',title:'下午骑行',sport:'cycling'};
  model.weeks[1].sessions.push(extra);
  const p=page(model,b=>b?{...model,preview_hash:'hash'}:model);
  await p.render();
  await p.click('week',1);
  await p.click('session','extra');
  assert.match(p.root.innerHTML,/下午骑行/);
  await p.click('edit');
  assert.match(p.root.innerHTML,/value="下午骑行"/);
  await p.click('cancel');
  await p.click('add');
  assert.match(p.root.innerHTML,/name="date"[^>]*value="2027-01-11"/);
  const patch={date:date(7),title:'拉长骑行',sport:'cycling',distance_m:12000,duration_min:33,detail:'轻松骑'};
  await p.submit(patch);
  assert.deepEqual(p.calls[1],{action:'add',patch,revision:'r1'});
  await p.click('cancel-preview');
  await p.click('cancel');
  await p.click('replan');
  assert.deepEqual(p.calls[2],{action:'replan',week:2,revision:'r1'});
});

test('preserve null weekday preferences, disclose forecast weeks and arithmetic split gaps',async()=>{
  const model=plan();
  model.settings.quality_day=model.settings.long_day=null;
  model.settings.events=[{name:'铁三',date:date(107),role:'primary',sport:'triathlon',distance_km:113,
    target_min:270,prior_min:300,splits:{swimming:36}}];
  model.analysis.events=[{gap_min:32,suggested_splits:{swimming:36,t1:4},description:'目标有挑战'}];
  model.weeks[1].status='forecast_only';
  const p=page(model);
  await p.render();
  await p.click('week',1);
  assert.match(p.root.innerHTML,/预测/);
  assert.match(p.root.innerHTML,/比目标多 32 分钟/);
  assert.match(p.root.innerHTML,/目标有挑战/);
  assert.match(p.root.innerHTML,/首次换项/);
  await p.click('settings');
  assert.match(p.root.innerHTML,/name="quality_day"[^<]*[\s\S]*?value="" selected/);
  await p.click('remove-event',0);
  assert.doesNotMatch(p.root.innerHTML,/name="e0_name"/);
  assert.equal(p.calls.length,1);
});

test('dismissing a suggestion needs confirmation, and duplicate clicks cannot save twice',async()=>{
  const model=plan();
  model.suggestions=[{id:'s',description:'建议调整强度'}];
  let finish;
  const p=page(model,b=>!b?model:b.confirm_hash?new Promise(r=>finish=r):{...model,preview_hash:'h'});
  await p.render();
  assert.match(p.root.innerHTML,/data-act="dismiss"/);
  await p.click('dismiss','s');
  assert.deepEqual(p.calls[1],{action:'dismiss',id:'s',revision:'r1'});
  const saving=p.click('confirm');
  await p.click('confirm');
  assert.equal(p.calls.length,3);
  finish({...model,version:2,revision:'r2',suggestions:[]});
  await saving;
  assert.doesNotMatch(p.root.innerHTML,/建议调整强度/);
});

test('pain blocks changing the schedule, permits logging feedback and remains visible after reload',async()=>{
  const model=plan();
  model.blocked=true;
  model.warnings=['已暂停排课','恢复状态待核对'];
  model.suggestions=[{id:'s',description:'建议调整强度'}];
  model.changes=[{id:'u',description:'自动减量',undoable:true}];
  const p=page(model,b=>b?{...model,preview_hash:'p',feedback:[{...b,planned:6}]}:model);
  await p.render();
  assert.match(p.root.innerHTML,/已暂停排课/);
  assert.doesNotMatch(p.root.innerHTML,/data-act="(add|edit|skip|lock|review|replan|accept|undo)"/);
  await p.click('feedback');
  await p.submit({effort:'stopped',reason:'pain',completed:3});
  assert.match(p.root.innerHTML,/data-act="confirm"/);
  assert.match(p.root.innerHTML,/疼痛/);
});

test('new evidence invalidates preview, preserves the editable draft and requires a fresh preview',async()=>{
  const model=plan();
  const p=page(model,(b,n)=>{
    if(!b)return n===1?model:{...model,revision:'r2'};
    if(b.confirm_hash)throw Error('档案已变化');
    return {...model,preview_hash:'p'};
  });
  await p.render();
  await p.click('edit');
  const patch={date:date(0),sport:'running',title:'未保存的改课',detail:'保留草稿',duration_min:'20',locked:'on'};
  await p.submit(patch);
  await p.click('confirm');
  assert.doesNotMatch(p.root.innerHTML,/data-act="confirm"/);
  assert.match(p.root.innerHTML,/未保存的改课/);
  await p.submit(patch);
  assert.equal(p.calls[4].revision,'r2');
  assert.equal(p.calls[4].confirm_hash,undefined);
});

test('feedback confirmation keeps course, count, effort and activity above the calendar when changing weeks',async()=>{
  const model=plan();
  model.activities=[{id:'ride',date:date(-1),sport:'running',distance_m:3600,duration_min:23}];
  const p=page(model,b=>b?{...model,feedback:[{...b,planned:6}],preview_hash:'hash'}:model);
  await p.render();
  await p.click('feedback');
  await p.submit({reason:'time',effort:'controlled',completed:3,activity_id:'ride'});
  await p.click('week',5);
  const summary=p.root.innerHTML.split('sc-calendar')[0];
  for(const value of ['训练第1天','3 / 6 组','可控','时间不足',date(-1),'3.6 公里']){
    assert.ok(summary.includes(value),value);
  }
});

test('profile blocked before first plan shows a safe empty state',async()=>{
  const p=page({...plan(),weeks:[],initial:[],blocked:true,warnings:['暂停排课'],version:0});
  await p.render();
  assert.match(p.root.innerHTML,/尚未建立训练周期/);
  assert.doesNotMatch(p.root.innerHTML,/0 周 \/ 0 天|确认保存|预览全周期计划/);
});

test('display the destination of a weekly forecast and flag an old forecast that has reached this week',async()=>{
  const model=plan();
  model.weeks[0].status='forecast_only';
  const p=page(model,b=>b?{...model,preview_hash:'h'}:model);
  await p.render();
  assert.match(p.root.innerHTML,/本周待复核/);
  await p.click('review');
  assert.match(p.root.innerHTML,/本机周期日历/);
  assert.match(p.root.innerHTML,/七天正式课表和设备安排保持不变/);
});

test('an explicitly undone change and a superseded change are distinct', async()=>{
  const model=plan();
  model.changes=[{id:'u',description:'曾减量 5 分钟',undone:true,undoable:false},
    {id:'v',description:'已手动更新',undoable:false}];
  const p=page(model,()=>model);
  await p.render();
  assert.match(p.root.innerHTML,/已撤销[^<]*<\/b>曾减量/);
  assert.equal(p.root.innerHTML.match(/已撤销/g).length,1);
  assert.doesNotMatch(p.root.innerHTML,/data-act="undo"/);
});
