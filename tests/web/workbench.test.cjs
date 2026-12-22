// Synthetic assistant journeys. Drive the real field readers and click handlers.
const test=require('node:test');
const assert=require('node:assert/strict');
const {runInNewContext}=require('node:vm');
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const flush=()=>new Promise(resolve=>setImmediate(resolve));
class Widget {
  children=[];dataset={};className='';value='';textContent='';isConnected=true;validity={valid:true};
  classList={add:key=>this.className+=' '+key};
  constructor(tag){this.tagName=tag.toUpperCase()}
  get lastElementChild(){return this.children.at(-1)}
  get all(){return this.children.flatMap(c=>[c,...c.all])}
  get text(){return this.textContent+this.children.map(c=>c.text).join('')}
  add(){} focus(){} scrollIntoView(){}
  addEventListener(){} setAttribute(){}
  append(...items){for(const e of items){e.remove();e.parentElement=this;this.children.push(e)}}
  remove(){if(this.parentElement)this.parentElement.children=this.parentElement.children.filter(c=>c!==this)}
  replaceChildren(...items){this.children=[];this.append(...items)}
  insertBefore(item,sibling){item.parentElement=this;this.children.splice(this.children.indexOf(sibling),0,item)}
  matches(s){
    if(s.startsWith('[name="'))return this.name===s.slice(7,-2);
    if(s.startsWith('.'))return this.className.split(' ').includes(s.slice(1));
    return s.split(',').includes(this.tagName.toLowerCase());
  }
  querySelector(s){return this.all.find(c=>c.matches(s))}
  closest(s){return this.matches(s)?this:this.parentElement?.closest(s)}
  click(){this.onclick()}
}
function fixture(){
  const main=new Widget('main'),calls=[],links=[];
  const ctx={document:{createElement:tag=>new Widget(tag),getElementById:()=>main},
    icon:()=>'',Option:class {},openTool:(...args)=>links.push(args),route:(...args)=>links.push(args)};
  ctx.window=ctx;
  for(const file of ['fields','workbench'])runInNewContext(readFileSync(
    join(__dirname,'../../src/athlete_growth/interfaces/web/static/'+file+'.js'),'utf8'),ctx);
  const data={date:'2026-01-05',timezone:'Asia/Shanghai',activities:[],today:{}};
  const tool=(name,properties={},required=[])=>({name,inputSchema:{properties,required},annotations:{readOnlyHint:true}});
  const catalog=ctx.trimateActions().map(e=>tool(e.id));
  const memory=tool('preview_training_memory',{
    kind:{type:'string',enum:['activity','body_status']},occurred_at:{type:'string',format:'date-time'},
    fields:{type:'object'}
  },['kind','occurred_at','fields']);
  const properties={occurred_at:{type:'string',format:'date-time'}};
  for(const key of ['fatigue','pain','soreness','mood','motivation','work_stress','rpe']){
    properties[key]={type:'integer',minimum:0,maximum:10};
  }
  for(const key of ['illness','travel','alcohol'])properties[key]={type:'boolean'};
  const checkIn=tool('preview_check_in',properties,['occurred_at','fatigue','pain','soreness','mood','motivation','illness']);
  const render=async(id,api,seed={})=>{
    ctx.renderWorkbench([...catalog,memory,checkIn,tool('confirm_training_memory')],data,async(path,body)=>{
      assert.equal(path,'workbench');calls.push(body);
      return api(body);
    },id,async()=>{},seed);
    await flush();
  };
  const input=key=>main.querySelector('[name="'+key+'"]');
  const submit=async()=>{main.querySelector('form').onsubmit({preventDefault(){}});await flush()};
  const click=async text=>{main.all.find(e=>e.tagName==='BUTTON'&&e.text.startsWith(text)).click();await flush()};
  return {ctx,main,render,calls,links,input,submit,click,memory,data,tool,checkIn};
}

test('assistant begins with tasks, keeps search and hides direct confirmations',async()=>{
  const {main,render,calls,click,links}=fixture();
  await render('');
  assert.equal(main.querySelector('form'),undefined);
  assert.equal(main.all.filter(e=>e.dataset.tool).length,61);
  assert.ok(!main.querySelector('.wb-index').open);
  assert.equal(main.all.some(e=>e.dataset.tool?.startsWith('confirm_')),false);
  const search=main.querySelector('.wb-search');
  search.value='改课';search.oninput();
  assert.match(main.querySelector('.wb-results').text,/调整单节课/);
  search.value='';search.oninput();
  await click('补记一次运动');
  assert.equal(links[0][0],'preview_training_memory');
  assert.equal(links[0][1].kind,'activity');
  await click('安排一周训练');
  assert.equal(links[1][0],'progress');
  assert.equal(calls.length,0);
});

test('manual distance, editable review and one explicit save preserve the profile time',async()=>{
  const {main,render,calls,input,submit,click,links}=fixture();
  const name='confirm_training_memory';
  await render('preview_training_memory',body=>{
    if(body.name==='preview_training_memory')return {name:body.name,next:{name,arguments:body.arguments}};
    if(body.name===name)return {name,preview:body.arguments,arguments:body.arguments,pending:true,token:'pending-'+calls.length};
    return {name,result:{kind:'activity',record_id:'fresh',saved:true}};
  },{kind:'activity',localOccurredAt:'2026-01-04T18:05'});
  assert.equal(input('kind').closest('.tf-input').hidden,true);
  assert.ok(!input('occurred_at').closest('.tf-time').open);
  assert.match(main.querySelector('.tf-time').text,/2026-01-04 18:05/);
  input('sport').value='running';input('distance_m').value='5.25';
  await submit();
  assert.equal(calls[0].arguments.fields.distance_m,5250);
  assert.equal(calls[0].arguments.occurred_at,'2026-01-04T18:05:00+08:00');
  assert.equal(calls.length,2);assert.equal(main.querySelector('form').hidden,true);
  assert.match(main.querySelector('.wb-out').text,/5.25 公里（5250 米）/);
  await click('返回修改');
  assert.equal(main.querySelector('form').hidden,false);
  assert.equal(main.all.some(e=>e.id==='wbConfirm'),false);
  input('distance_m').value='6';await submit();
  assert.equal(calls[2].arguments.fields.distance_m,6000);
  assert.equal(calls.some(c=>c.consent),false);
  await click('确认保存');
  assert.deepEqual({...calls.at(-1)},{token:'pending-4',consent:true});
  await click('查看这次训练');
  assert.deepEqual(links.at(-1),['analysis','fresh']);
});

test('opening notes without a type allows switching, a workout note skips the type picker',()=>{
  const {ctx,memory,data}=fixture();
  const picker=seed=>ctx.trainingFields(memory,data,seed).element.querySelector('[name="kind"]').closest('.tf-input');
  assert.ok(!picker({}).hidden);
  assert.equal(picker({kind:'body_status'}).hidden,true);
});

test('daily options use a read-only preview, never preselect or save automatically',async()=>{
  const {main,render,calls,click}=fixture();
  const decision='preview_training_decision',name='confirm_training_decision';
  const result={day:'2026-01-04',risk_level:'unknown',safety_actions:[],options:[{id:'pause',description:'暂缓'}]};
  await render(decision,body=>body.name===decision?{name:decision,result,next:{name,arguments:{preview_hash:'v'}}}:
    {name,pending:true,arguments:body.arguments,preview:result,token:'unused'});
  assert.equal(calls.length,1);
  assert.equal(calls[0].name,decision);
  assert.match(main.text,/还不确定今天的状态/);
  await click('暂停训练');
  assert.deepEqual({...calls[1].arguments},{preview_hash:'v',selected_option:'pause'});
  await click('重新选择');
  assert.equal(calls.at(-1).name,decision);
  assert.equal(calls.some(c=>c.consent),false);
});

test('check-in requires explicit answers, including zero scores and negative flags',()=>{
  const {ctx,data,checkIn}=fixture();
  const {read,element}=ctx.trainingFields(checkIn,data);
  assert.throws(read,/疲劳/);
  for(const e of element.all.filter(e=>e.type==='radio'&&['0','false'].includes(e.value))){
    if(e.name!=='alcohol'){e.checked=true;e.onchange()}
  }
  assert.throws(read,/饮酒/);
  const e=element.querySelector('[name="alcohol"]');e.checked=true;e.onchange();
  assert.equal(read().pain,0);assert.equal(read().travel,false);assert.equal(read().alcohol,false);
});

test('check-in shows three questions per step, blocks missing answers and reviews only after the last step',async()=>{
  const {main,render,calls,input,submit,click}=fixture();
  const name='confirm_check_in';
  await render('preview_check_in',body=>{
    if(body.name==='preview_check_in')return {name:body.name,next:{name,arguments:body.arguments}};
    if(body.name===name)return {name,preview:{check_in:body.arguments},arguments:body.arguments,pending:true,token:'ready'};
    return {name,result:{confirmed:true}};
  });
  const page=()=>main.all.find(e=>e.matches('.tf-step')&&!e.hidden);
  const select=(key,value)=>{
    const group=page().all.filter(e=>e.name===key);
    for(const e of group)e.checked=e.value===String(value);
    group.find(e=>e.checked).onchange();
  };
  assert.equal(page().all.filter(e=>e.matches('.tf-answers')).length,3);
  assert.ok(!main.all.some(e=>e.checked));
  select('fatigue',0);select('soreness',10);
  await submit();
  assert.match(main.querySelector('.danger').text,/疼痛/);
  select('pain',0);
  await submit();
  assert.match(main.querySelector('.tf-progress').text,/2 \/ 3/);
  select('mood',8);
  await click('上一步');
  assert.equal(input('pain').checked,true);
  assert.match(page().text,/10 分/);
  await submit();
  assert.match(page().text,/8 分/);
  select('motivation',3);select('work_stress',0);
  await submit();
  assert.match(main.querySelector('.tf-progress').text,/3 \/ 3/);
  select('travel',false);select('alcohol',false);
  await submit();
  assert.match(main.querySelector('.danger').text,/身体不适/);
  assert.equal(calls.length,0);
  select('illness',false);
  await submit();
  assert.equal(calls.length,2);assert.equal(calls[0].arguments.illness,false);
  assert.equal(calls[0].arguments.pain,0);assert.equal(calls[0].arguments.mood,8);
  assert.ok(!calls.some(c=>c.consent));
  await click('返回修改');await click('上一步');
  select('mood',6);
  await submit();await submit();
  assert.equal(calls[2].arguments.mood,6);
  await click('确认保存');
  assert.deepEqual({...calls.at(-1)},{token:'ready',consent:true});
  assert.equal(calls.filter(c=>c.consent).length,1);
});
