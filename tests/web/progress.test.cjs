const assert=require('node:assert/strict');
const test=require('node:test');
const {planFocus,scheduleRows,planning,session}=require('../../src/athlete_growth/interfaces/web/static/progress.js');
const date='2026-05-30';
const goal={title:'第一个 10 公里',goal_type:'sport',days_left:35};
const planned={date,sport:'running',duration_min:30,goal_title:goal.title,session_type:'aerobic'};
const report={date,goals:[goal],sessions:[]};

test('the starting action follows confirmed goals, with a way back to unfinished drafts',()=>{
  const empty={...report,goals:[]};
  assert.equal(planFocus(empty).action,'propose_goal');
  assert.match(planning(empty),/list_open_planning_drafts/);
  assert.doesNotMatch(planning(empty),/data-pg-tool="preview_plan"/);
  assert.equal(planFocus(report).action,'preview_plan');
  assert.equal(planFocus({...report,goals:[{...goal,days_left:-1}]}).action,'preview_goal_change');
  assert.equal(planFocus({...report,goals:[{...goal,days_left:null}]}).action,'preview_plan');
});

test('today, future and previous sessions have different next actions',()=>{
  const past={...planned,date:'2026-05-29'};
  const future={...planned,date:'2026-06-01'};
  const withSessions=sessions=>planFocus({...report,sessions});
  assert.equal(withSessions([past,planned,future]).action,'preview_plan_execution');
  assert.equal(withSessions([past,{...planned,status:'partial'},future]).action,'list_training_plans');
  assert.equal(withSessions([past]).action,'preview_plan_execution');
  assert.equal(withSessions([{...planned,status:'skipped'}]).action,'preview_plan');
  assert.equal(withSessions([{...planned,goal_title:null}]).action,'review_plan');
  assert.doesNotMatch(planning({...report,sessions:[planned]}),/data-pg-tool="confirm_/);
});

test('pending excludes future and already reviewed sessions even when feedback is zero',()=>{
  const yesterday={...planned,date:'2026-05-29'},older={...planned,date:'2026-05-28'};
  const partial={...planned,status:'partial',pain_after:0,rpe:0};
  const later={...planned,date:'2026-05-31'};
  const rows=[older,yesterday,partial,planned,later];
  assert.deepEqual(scheduleRows(rows,date,'waiting'),[planned,yesterday,older]);
  assert.deepEqual(scheduleRows(rows,date,'past'),[partial]);
  assert.deepEqual(scheduleRows(rows,date,'upcoming'),[partial,planned,later]);
  assert.deepEqual(scheduleRows(rows,date,'all'),[partial,planned,later,yesterday,older]);
  assert.match(session(partial,date),/疼痛 0\/10/);
  assert.match(session(partial,date),/部分完成/);
  assert.match(session(planned,date),/待核对/);
  assert.match(session(later,date),/已安排/);
  assert.equal(rows[0],older);
});

test('goals remain text in both the summary and schedule',()=>{
  const item={...planned,goal_title:'<unsafe>'};
  const markup=planning({...report,sessions:[item],goals:[{...goal,title:item.goal_title}]});
  assert.doesNotMatch(markup,/<unsafe>/);
  assert.match(markup,/&lt;unsafe&gt;/);
  assert.match(session(item,date),/&lt;unsafe&gt;/);
});
