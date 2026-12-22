const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const test=require('node:test');
const assert=require('node:assert/strict');
const {runInNewContext}=require('node:vm');
const code=readFileSync(join(__dirname,'../../src/athlete_growth/interfaces/web/static/calendar.js'),'utf8');

function calendar(){
  const page={querySelector:()=>({focus(){}})};
  const main={querySelector:()=>page};
  const context={window:{},document:{getElementById:()=>main}};
  runInNewContext(code,context);
  const data={date:'2026-09-01',start_date:'2026-09-01',timezone:'Asia/Shanghai',
    activities:[{id:'first',date:'2026-09-01',sport:'running',sport_label:'跑步',sport_type:'running'}]};
  const visits=[];
  const render=day=>context.window.renderCalendar(data,id=>visits.push(id),{
    day,health:date=>visits.push(date)
  });
  const click=dataset=>page.onclick({target:{closest:()=>({dataset})}});
  return {main,render,click,visits};
}

test('a day linked before the first workout stays selected across month boundaries',()=>{
  const {main,render,click,visits}=calendar();
  render('2026-08-31');
  assert.match(main.innerHTML,/8 月 31 日 · 周一/);
  assert.match(main.innerHTML,/当天没有符合条件的活动记录/);
  assert.doesNotMatch(main.innerHTML,/data-session="/);
  click({healthy:'open'});
  click({jump:'today'});
  assert.match(main.innerHTML,/9 月 1 日 · 周二/);
  assert.match(main.innerHTML,/data-session="0"/);
  click({session:'0'});
  assert.deepEqual(visits,['2026-08-31','first']);
});

test('ordinary calendar navigation starts on today and does not select a future date',()=>{
  const {render,click,visits}=calendar();
  for(const date of [undefined,'','2026-10-01']){
    render(date);
    click({healthy:'open'});
  }
  assert.deepEqual(visits,Array(3).fill('2026-09-01'));
});
