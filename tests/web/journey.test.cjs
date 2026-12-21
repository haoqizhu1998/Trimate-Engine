// No browser, storage or network. Dates are the dashboard's profile-local days.
const test=require('node:test');
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const {runInNewContext}=require('node:vm');
const context={window:{},html:s=>String(s),icon:()=>''};
const source=join(__dirname,'../../src/athlete_growth/interfaces/web/static/journey.js');
runInNewContext(readFileSync(source,'utf8'),context);
const {compareWeek,focus}=context.window.Journey;
const workout=(date,duration_min)=>({date,duration_min});
test('includes boundaries, deduplicates days, and excludes outside dates',()=>{
  const rows=[workout('2025-12-23',200),workout('2025-12-24',21),workout('2025-12-30',17),
    workout('2025-12-31',36),workout('2026-01-06',14),workout('2026-01-06',25),workout('2026-01-07',110)];
  const {current,prior,delta}=compareWeek(rows,'2026-01-06');
  assert.equal(current.days,2);
  assert.equal(current.rows.length,3);
  assert.equal(current.longest.duration_min,36);
  assert.equal(current.minutes,75);
  assert.equal(prior.minutes,38);
  assert.equal(delta,37);
  assert.equal(compareWeek(rows,'2026-01-06',1).current.minutes,38);
});
test('no data and partial observations do not create an apparent duration gain',()=>{
  const rows=[workout('2026-02-01',38),workout('2026-01-22',null),workout('2026-01-21',14)];
  const {prior,delta}=compareWeek(rows,'2026-02-01');
  assert.equal(prior.missing,1);
  assert.equal(prior.minutes,14);
  assert.equal(delta,null);
  assert.equal(compareWeek([],'2026-01-01').current.minutes,null);
  assert.equal(compareWeek(rows,'2026-01-21').delta,null);
});
test('prioritizes safety, then sync status, then plan checks or a body note',()=>{
  const d={date:'2026-05-12',today:{risk:'high',actions:['已有安全提示']},sync:{status:'failed'},
    activities:[workout('2026-05-12',21)],plans:[{}]};
  assert.match(focus(d),/已有安全提示/);
  d.today.risk='unknown';
  assert.match(focus(d),/get_sync_status/);
  d.sync.status='completed';
  assert.match(focus(d),/list_plan_execution/);
  d.plans=[];
  assert.match(focus(d),/data-kind="body_status"/);
  d.activities=[];
  assert.match(focus(d),/preview_check_in/);
});
