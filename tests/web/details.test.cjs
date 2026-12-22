// The timeline and its summaries run on synthetic records. Never load the athlete vault.
const assert=require('node:assert/strict');
const test=require('node:test');
const {
  details,filterActivities,headlineMetrics,logEntry,mapEligible,noteFor,takeaway
}=require('../../src/athlete_growth/interfaces/web/static/history.js');
const today='2026-04-27';
const run={
  id:'spring',date:today,time:'05:30',sport:'running',sport_type:'running',sport_label:'跑步',
  source_label:'佳明中国区',sources:['garmin-cn'],distance_m:4000,duration_min:24,
  avg_hr:142,pace_min_per_km:6,avg_power_w:210
};
const report={
  laps:[1,2,3,4].map(index=>({index,distance_m:1000})),feedback:['合成记录'],gaps:[],windows:[],
  halves:{metric:'pace_min_per_km',status:'descriptive',lap_count:4,
          first_half_median:6.25,second_half_median:5.75,difference_percent:-8}
};
test('a faster closing split means a smaller pace or a higher cycling speed',()=>{
  assert.match(takeaway(run,report),/后 2 圈比前 2 圈每公里快 30 秒/);
  function halves(metric,first,last){
    return takeaway(run,{...report,halves:{...report.halves,metric,
      first_half_median:first,second_half_median:last}});
  }
  assert.match(halves('pace_min_per_100m',1.5,1.7),/每 100 米慢 12 秒/);
  assert.match(halves('speed_km_per_hour',30,32.4),/快 2.4 km\/h/);
  assert.match(halves('pace_min_per_km',6,7.5),/慢 1 分 30 秒/);
  assert.match(halves('pace_min_per_km',6.001,6.002),/配速持平/);
});
test('missing or confounded evidence cannot create a claim about the second half',()=>{
  const limited={...report,gaps:['仅部分分圈']};
  assert.doesNotMatch(takeaway(run,limited),/快|慢|持平/);
  const aerobic={core_dimensions:{late_endurance_maintenance:{status:'context_confounded'}}};
  assert.match(takeaway(run,{...report,aerobic}),/不比较速度/);
  const similar={status:'descriptive',metric:'pace_min_per_km',sample_count:3,median:6.5,current:6};
  assert.match(takeaway(run,{...limited,comparable:similar}),/3 次相似训练.*快 30 秒/);
  assert.doesNotMatch(takeaway(run,{...limited,comparable:{...similar,sample_count:2}}),/快|慢/);
  assert.doesNotMatch(takeaway(run,{...limited,comparable:{...similar,current:null}}),/快|慢/);
});
test('summary shows recorded metrics only, and secondary evidence is disclosed on demand',()=>{
  assert.deepEqual(headlineMetrics(run),['distance_m','duration_min','pace_min_per_km','avg_hr']);
  assert.deepEqual(headlineMetrics({sport:'other',duration_min:34,distance_m:0,rpe:0}),['duration_min','rpe']);
  const markup=details({...run,name:'<untrusted>'},report,new Map(),'sensor <name>',today);
  assert.doesNotMatch(markup,/<untrusted>|<name>/);
  assert.match(markup,/&lt;untrusted&gt;/);
  assert.match(markup,/记练后体感/);
  assert.match(markup,/<details class="hx-laps"><summary>逐圈记录 · 4 圈/);
  assert.doesNotMatch(markup,/<table/);
  assert.match(markup,/看本次足迹/);
  assert.match(markup,/找相似路线/);
});
test('indoor and manual workouts cannot suggest a route or trigger a second activity',()=>{
  for(const sport_type of ['treadmill_running','indoor_running','virtual_run']){
    assert.equal(mapEligible({...run,sport_type}),false);
  }
  assert.equal(mapEligible({...run,sources:['garmin-global']}),true);
  const earlier={...run,sources:['manual'],date:'2026-04-23'};
  const markup=details(earlier,report,new Map(),'',today);
  assert.doesNotMatch(markup,/看本次足迹|找相似路线/);
  assert.match(markup,/补记当天体感/);
  assert.deepEqual(noteFor(earlier,today),{kind:'body_status',localOccurredAt:'2026-04-23T05:30'});
  assert.deepEqual(noteFor(run,today),{kind:'body_status'});
});
test('sport, date, source, hardware, sort and search filter the timeline without mutating it',()=>{
  const label=new Map([[run.id,'Handset X']]);
  const longer={...run,id:'old',date:'2026-04-20',distance_m:6000,sport_type:'track_running'};
  const bike={...run,id:'bike',sport:'cycling',sport_type:'cycling',date:'2025-09-18'};
  const all=[run,longer,bike];
  const ids=filters=>filterActivities(all,filters,label,today).map(r=>r.id);
  assert.deepEqual(ids({sport:'running','hx-sort':'distance_m'}),['old','spring']);
  assert.deepEqual(ids({sport:'kind:track_running'}),['old']);
  assert.deepEqual(ids({days:'7'}),['spring']);
  assert.deepEqual(ids({days:'year:2025'}),['bike']);
  assert.deepEqual(ids({days:'custom','hx-start':'2026-04-20','hx-end':'2026-04-20'}),['old']);
  assert.deepEqual(ids({'hx-device':'hardware:Handset X','hx-search':'handSET'}),['spring']);
  assert.deepEqual(ids({'hx-device':'佳明中国区','hx-sort':'asc'}),['bike','old','spring']);
  assert.deepEqual(ids({}),['spring','old','bike']);
  assert.match(logEntry({...run,name:'<x>'},null,true,'date'),/&lt;x&gt;/);
});
