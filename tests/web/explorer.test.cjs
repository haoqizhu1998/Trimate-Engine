// node --test tests/web/explorer.test.cjs
// Exercise the map closure in isolation using only synthetic points at the equator.
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {test} = require('node:test');
const {runInNewContext} = require('node:vm');
const src = readFileSync(join(__dirname,'../../src/athlete_growth/interfaces/web/static/explorer.js'),'utf8');
function fixture(points) {
  const widgets={};
  const env = {
    window:{},document:{getElementById:id=>widgets[id]??={}},
    requestAnimationFrame:()=>1,clearInterval(){},Option:class {}
  };
  runInNewContext(src.replace('return {open,close,setMode,refreshDetail};', `
    base={base:{a:{c:[0,0]},b:{c:[100000,0]}}};
    bridge={canOpen:()=>true};
    return {
      set:decode,measure:(ids,rad)=>coverage(runs.filter(r=>ids.includes(r.id)),rad),
      missing:id=>{
        period='all';pendingId=id;
        choose();
        return rows.length;
      },
      jumpTo:i=>{
        rows=runs;
        scores=coverage(rows,150);
        jump(i+1);
        return scores[i].added?gainBox(rows[i],scores[i]):null;
      }
    };
  `),env);
  const map = env.window.TrimateMap;
  function replace(items){
    map.set({runs:items.map((lines,id)=>({
      id, date:id===0?'2024-12-31':'2025-01-01',
      segments:lines.map(line=>line.map(x=>[x/6378137*180/Math.PI,0]))
    }))});
  }
  replace(points);
  return {replace,score:(ids,radius=150)=>map.measure(ids,radius),widgets,jumpTo:map.jumpTo,missing:map.missing};
}
const short = [[0,50,100]], longer = [[0,50,100,150,200]];
test('selected month has its own total but replaying a previous route adds no cells',()=>{
  const {score}=fixture([short,short,longer]);
  const [original,repeat,extended]=score([0,1,2]);
  const [monthRepeat,monthExtended]=score([1,2]);
  assert.equal(monthRepeat.all,original.all);
  assert.equal(monthRepeat.added,0);
  assert.equal(monthRepeat.prior,1);
  assert.equal(monthExtended.prior,2);
  assert.deepEqual(monthExtended.cells,extended.cells);
  assert.ok(extended.added>0);
  assert.equal(extended.cells.length,extended.added);
  assert.equal(extended.all,repeat.all+extended.added);
  assert.equal(new Set([...original.cells,...extended.cells]).size,extended.all);
});
test('a first run is distinct from a repeat, including when cities use identical local grid keys',()=>{
  const {score}=fixture([short,[[100000,100050,100100]],short]);
  const [a,b,c]=score([0,1,2]);
  assert.equal(a.prior,0);
  assert.equal(b.prior,0);
  assert.equal(b.added,a.added);
  assert.equal(b.all,a.all*2);
  assert.equal(c.prior,1);
  assert.equal(c.added,0);
});
test('laps deduplicate and gaps never connect; changing radius or replacing history invalidates gains',()=>{
  const {score,replace}=fixture([[[0,50,100,50,0],[1500,1550,1600]],short]);
  const pair=score([0,1]);
  assert.equal(pair[0].all,2*score([1])[0].all);
  assert.equal(pair[1].added,0);
  assert.ok(score([0],350)[0].added>pair[0].added);
  assert.equal(score([0],150)[0].added,pair[0].added);
  replace([[[1500,1550,1600]],short]);
  const latest=score([1])[0];
  assert.equal(latest.prior,1);
  assert.equal(latest.added,latest.all);
});
test('timeline distinguishes no earlier evidence, known cells and an extension west of the origin',()=>{
  const {widgets,jumpTo}=fixture([short,short,[[100,50,0,-50,-100]]]);
  assert.ok(jumpTo(0));
  assert.match(widgets.gainTitle.textContent,/首条/);
  assert.equal(jumpTo(1),null);
  assert.equal(widgets.focusGain.disabled,true);
  assert.equal(widgets.focusGain.hidden,true);
  assert.match(widgets.compactGain.textContent,/本次新增约 0 km²/);
  assert.equal(widgets.addedArea.textContent,'0 km²');
  const [left,top,right,bottom]=jumpTo(2);
  assert.ok(left<0 && right<0 && top<0 && bottom>0);
  assert.equal(widgets.focusGain.disabled,false);
  assert.equal(widgets.focusGain.hidden,false);
  assert.match(widgets.gainNote.textContent,/此前 2 条/);
  assert.equal(widgets.mapSingle.value,'3');
  assert.equal(widgets.timeline.value,'3');
});
test('no position for a requested run never borrows the latest available route',()=>{
  const {widgets,missing}=fixture([short]);
  widgets.region={replaceChildren(){}};
  assert.equal(missing('run-without-position'),0);
  assert.ok(widgets.mapData.hidden);
  assert.equal(widgets.noGps.hidden,false);
  assert.equal(widgets.gpsBack.hidden,false);
  assert.equal(widgets.gpsAll.hidden,false);
  assert.match(widgets.gpsHint.textContent,/暂时无法估算/);
});
