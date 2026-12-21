// Run with node --test tests/unit/test_web_milestones.cjs. All records are synthetic.
const test = require('node:test');
const assert = require('node:assert/strict');
const {milestones,renderMilestone} = require('../../src/athlete_growth/interfaces/web/static/history.js');

const session = (id, date, distance_m, duration_min, sport_type='lap_swimming') => ({
  id, date, time:'09:00', distance_m, duration_min, sport_type
});
const here = session('current','2026-03-04',1250,40);
const sample = [
  session('same-day','2026-03-04',4000,120),
  session('later','2026-03-05',3700,160),
  session('open-water','2026-03-02',2000,60,'open_water_swimming'),
  session('start','2025-12-30',1000,42),
  session('missing','2026-03-03',null,25),
  session('evening','2026-03-01',1100,35),
  session('morning','2026-03-01',900,30),
  session('zero','2026-03-02',0,null),
  here
];
test('only earlier dates with exact sport types count, days deduplicate and missing values stay missing',()=>{
  const result=milestones(here,sample);
  assert.equal(result.days,5);
  assert.equal(result.key,'distance_m');
  assert.equal(result.count,5);
  assert.equal(result.prior.length,3);
  assert.equal(result.median,1000);
  assert.equal(result.peak.row.id,'evening');
  assert.equal(result.current,1250);
  assert.equal(result.high,true);
});
test('switching to duration includes entries with no distance and uses integer seconds',()=>{
  const result=milestones(here,sample,'duration_min');
  assert.equal(result.prior.length,4);
  assert.equal(result.median,1950);
  assert.equal(result.current,2400);
  assert.equal(result.peak.row.id,'start');
  assert.equal(result.high,false);
});
test('strength training without distance and a rounded tie cannot create a new high',()=>{
  const a=session('now','2026-03-05',null,60.001,'strength_training');
  const b=session('before','2026-03-03',null,60,'strength_training');
  const result=milestones(a,[a,b],'distance_m');
  assert.equal(result.key,'duration_min');
  assert.equal(result.high,false);
  assert.equal(result.current,result.peak.amount);
});
test('no invented comparison for first records, generic sport types or unusable numbers',()=>{
  assert.equal(milestones(here,[here]).high,false);
  assert.equal(milestones(here,[here]).days,1);
  assert.equal(milestones({...here,sport_type:'unknown'},sample),null);
  assert.equal(milestones({...here,sport_type:'other'},sample),null);
  const result=milestones({...here,distance_m:Infinity,duration_min:-1},sample);
  assert.equal(result.high,false);
  assert.equal(result.key,undefined);
  assert.equal(result.current,null);
});
test('references stay scoped, labels are text, and long histories only draw recent bars',()=>{
  const host={querySelector:()=>({}),querySelectorAll:()=>[]};
  const rows=Array.from({length:30},(_,i)=>session('entry-'+i,'2026-01-'+String(i+1).padStart(2,'0'),2000-i,25));
  renderMilestone(host,{...here,sport_label:'<test>'},rows);
  assert.doesNotMatch(host.innerHTML,/<test>/);
  assert.match(host.innerHTML,/&lt;test&gt;/);
  assert.equal(host.innerHTML.match(/data-point-text=/g).length,11);
  assert.match(host.innerHTML,/data-compare="entry-0"/);
  assert.match(host.innerHTML,/data-compare="entry-29"/);
  assert.doesNotMatch(host.innerHTML,/data-compare="entry-1"/);
});
