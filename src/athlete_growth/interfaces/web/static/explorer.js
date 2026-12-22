/* All geometry and history stay on this machine. Local OSM layers use Web Mercator. */
'use strict';
window.TrimateMap = (() => {
  const R = 6378137, deg = Math.PI/180, square = 50;
  const el = id => document.getElementById(id);
  const clamp = (a,l,h) => Math.min(h,Math.max(l,a));
  const midpoint = b => [(b[0]+b[2])/2,(b[1]+b[3])/2];
  const ground = y => 1/Math.cosh(y/R);
  const project = ([lon,lat]) => [R*lon*deg,-R*Math.asinh(Math.tan(clamp(lat,-85,85)*deg))];
  const inside = (a,b) => a[0]<=b[2] && a[1]<=b[3] && a[2]>=b[0] && a[3]>=b[1];
  function bounds(points){
    let l=Infinity,t=Infinity,r=-Infinity,b=-Infinity;
    for(const [x,y] of points){l=Math.min(x,l);t=Math.min(y,t);r=Math.max(x,r);b=Math.max(y,b)}
    return [l,t,r,b];
  }
  const union = rs => bounds(rs.flatMap(r=>[r.box.slice(0,2),r.box.slice(2)]));
  const median = a => a.sort((x,y)=>x-y)[Math.floor(a.length/2)];
  const km = (runs,n=1) => runs.some(r=>Number.isFinite(r.distance_m))?
    (runs.reduce((s,r)=>s+(r.distance_m||0),0)/1000).toFixed(n)+' km':'—';
  const name = code => groups.get(code)?.name||'全部地区';
  const display = n => (n*square*square/1e6).toFixed(2);
  const addedLabel = n => n?('+'+(n<4?n*square*square+' m²':display(n)+' km²')):'0 km²';
  let base=null,raw=null,groups,runs=[],area='',period='365',radius=350;
  let rows=[],scores=[],step=0,mode='fog',selected=false,showLatest=true;
  let showGain=true,scoredRadius=null,pendingId='';
  let observer=null, playTimer=0, tick=0, gridDirty=true, mount=0, frame=0;
  let W=1,H=1,ratio=1,z=1,cx=0,cy=0,cv,ctx,layer,shadow,geo,pins=[];
  let bridge=null, incoming=false;
  const xy = (x,y) => [W/2+(x-cx)*z,H/2+(y-cy)*z];
  const levels = {
    park:['#203f36',0],water:['#0a455c',0],flow:['#155574',2],stream:['#195168',1],
    path:['#2c444b',.62],street:['#344b58',.85],main:['#516677',1.25],express:['#627684',1.55]
  };
  function markCity(r){
    const sample=r.parts.flat(), x=median(sample.map(p=>p[0])), y=median(sample.map(p=>p[1]));
    const nearest=(c) => Math.hypot(x-c[0],y-c[1])*ground(y);
    let dist=Infinity, code;
    for(const [k,g] of groups){
      const d=nearest(g.c);
      if(d<dist&&d<(g.reference?37000:24000)){dist=d;code=k}
    }
    if(!code){
      let city=null;dist=25000;
      for(const p of base.overview?.places||[]){
        const d=nearest(p);
        if(d<dist){city=p;dist=d}
      }
      code='zone-'+Math.round(x/1000)+'-'+Math.round(y/1000);
      const label=city?.[2]||'区域 '+(1+[...groups.values()].filter(g=>!g.reference).length);
      groups.set(code,{c:[x,y],name:label});
    }
    return code;
  }
  function decode(doc){
    raw=doc;groups=new Map();scoredRadius=null;
    for(const [k,g] of Object.entries(base.base||{})){
      if(g.c?.length===2)groups.set(k,{c:g.c,name:base.regions?.[k]||k,reference:true});
    }
    runs=doc.runs.map(r=>{
      const parts=r.segments.map(seg=>seg.map(project));
      const o={id:r.id,date:r.date,parts,distance_m:r.distance_m,box:bounds(parts.flat())};
      o.city=markCity(o);return o;
    });
  }
  // Sample each recorded segment separately. A city's grid is stable across dates
  // and radius changes, so the same track can be replayed without sampling it again.
  const stride=2000000;
  function centres(r){
    if(r.centres)return r.centres;
    const origin=groups.get(r.city).c,mult=ground(origin[1])/square;
    const keys=new Set();
    function visit(x,y){
      keys.add(Math.round((x-origin[0])*mult)*stride+Math.round((y-origin[1])*mult));
    }
    for(const p of r.parts){
      visit(...p[0]);
      for(let i=1;i<p.length;i++){
        const [x,y]=p[i-1],dx=p[i][0]-x,dy=p[i][1]-y;
        const n=Math.max(1,Math.ceil(Math.hypot(dx,dy)*mult*2));
        for(let j=1;j<=n;j++)visit(x+dx*j/n,y+dy*j/n);
      }
    }
    return r.centres=Float64Array.from(keys);
  }
  function sweep(chosen,disk,saveGain){
    const byCity=new Map();
    let total=0;
    for(const r of chosen){
      if(!byCity.has(r.city))byCity.set(r.city,{prior:0,touched:new Set(),lit:new Set()});
      const city=byCity.get(r.city),before=city.lit.size,found=[];
      for(const key of centres(r)){
        if(city.touched.has(key))continue;
        city.touched.add(key);
        for(const d of disk){
          const cell=key+d;
          if(city.lit.has(cell))continue;
          city.lit.add(cell);
          if(saveGain)found.push(cell);
        }
      }
      if(saveGain)r.gain={prior:city.prior,added:found.length,cells:Float64Array.from(found)};
      city.prior++;
      total+=city.lit.size-before;
      r.filteredTotal=total;
    }
  }
  function coverage(chosen,rad){
    const disk=[];
    for(let y=-rad/square;y<=rad/square;y++)for(let x=-rad/square;x<=rad/square;x++)
      if(x*x+y*y<=(rad/square)**2)disk.push(x*stride+y);
    // TrackIndex provides an ordered snapshot, including earlier runs on the same day.
    // Historical first visits never change when a month or area is selected.
    if(scoredRadius!==rad){
      sweep(runs,disk,true);
      scoredRadius=rad;
    }
    const included=new Map();
    let filtered=false,total=0;
    for(const r of chosen){
      const earlier=included.get(r.city)||0;
      if(r.gain.prior!==earlier)filtered=true;
      included.set(r.city,earlier+1);
    }
    if(filtered)sweep(chosen,disk,false);
    return chosen.map(r=>({...r.gain,all:filtered?r.filteredTotal:(total+=r.gain.added)}));
  }
  function drawBase(){
    const l=cx-W/(2*z),t=cy-H/(2*z),rr=cx+W/(2*z),bb=cy+H/(2*z);
    geo.fillStyle='#14252f';geo.fillRect(0,0,W,H);
    const names=[];
    if(z<.004&&base.overview){
      geo.fillStyle='#0c3146';geo.fillRect(0,0,W,H);
      for(const [k,color] of [['land','#1a303b'],['lakes','#14536c'],['rivers','#236078'],['borders','#435865']]){
        geo.beginPath();
        for(const line of base.overview[k]||[]){
          line.forEach(([x,y],i)=>geo[i?'lineTo':'moveTo'](...xy(x,y)));
        }
        if(k==='land'||k==='lakes'){geo.fillStyle=color;geo.fill('evenodd')}
        else{geo.lineWidth=1;geo.strokeStyle=color;geo.stroke()}
      }
      for(const [x,y,n,rank] of base.overview.places||[])if(rank<3)names.push([...xy(x,y),n,rank]);
    }else{
      const unit=10**Math.ceil(Math.log10(50*ground(cy)/z)),sp=unit*z/ground(cy);
      geo.strokeStyle='#20323a';geo.lineWidth=1;geo.beginPath();
      for(let x=(-l*z)%sp;x<W;x+=sp){geo.moveTo(x,0);geo.lineTo(x,H)}
      for(let y=(-t*z)%sp;y<H;y+=sp){geo.moveTo(0,y);geo.lineTo(W,y)}
      geo.stroke();
      for(const g of Object.values(base.base||{})){
        const [ox,oy]=g.c, [u,v]=xy(ox,oy);
        const view=[l-ox,t-oy,rr-ox,bb-oy];
        for(const [key,[color,w]] of Object.entries(levels)){
          if((key==='path'&&z<.045)||(key==='street'&&z<.011)||(key==='stream'&&z<.02))continue;
          geo.beginPath();
          for(const p of g.l?.[key]||[]){
            if(!p.box){
              let a=p[0],b=p[1],c=a,h=b;
              for(let j=2;j<p.length;j+=2){
                a=Math.min(a,p[j]);b=Math.min(b,p[j+1]);c=Math.max(c,p[j]);h=Math.max(h,p[j+1]);
              }
              p.box=[a,b,c,h];
            }
            if(!inside(p.box,view))continue;
            geo.moveTo(u+z*p[0],v+z*p[1]);
            for(let i=2;i<p.length;i+=2)geo.lineTo(u+z*p[i],v+z*p[i+1]);
            if(!w)geo.closePath();
          }
          if(w){geo.strokeStyle=color;geo.lineWidth=w*clamp(Math.sqrt(z/.055),.6,2);geo.stroke()}
          else{geo.fillStyle=color;geo.fill()}
        }
        for(const [x,y,n,rank] of g.names||[]){
          if(rank<(z<.01?2:z<.045?3:z<.11?4:z<.25?5:7))names.push([u+x*z,v+y*z,n,rank]);
        }
      }
    }
    geo.textAlign='center';geo.textBaseline='middle';geo.lineJoin='round';
    const used=[],labels=new Set();
    for(const [x,y,n,rank] of names.sort((a,b)=>a[3]-b[3])){
      if(x<25||x>W-25||y<15||y>H-15||labels.has(n))continue;
      geo.font=(rank<2?'bold 14':'12')+'px -apple-system,sans-serif';
      const w=geo.measureText(n).width/2+13,rect=[x-w,y-16,x+w,y+16];
      if(used.some(o=>inside(o,rect)))continue;
      used.push(rect);labels.add(n);
      geo.strokeStyle='#142732';geo.lineWidth=3;geo.strokeText(n,x,y);
      geo.fillStyle=rank<2?'#c5d3dc':'#8fa8b0';geo.fillText(n,x,y);
    }
    gridDirty=false;
  }
  function path(c,r){
    for(const seg of r.parts){
      c.moveTo(...xy(...seg[0]));
      for(let i=1;i<seg.length;i++)c.lineTo(...xy(...seg[i]));
    }
  }
  function gainBox(r,score){
    const [ox,oy]=groups.get(r.city).c,unit=square/ground(oy);
    let l=Infinity,t=Infinity,right=-Infinity,bottom=-Infinity;
    for(const cell of score.cells){
      const i=Math.round(cell/stride),j=cell-i*stride;
      l=Math.min(l,i);t=Math.min(t,j);right=Math.max(right,i);bottom=Math.max(bottom,j);
    }
    return [ox+(l-.5)*unit,oy+(t-.5)*unit,ox+(right+.5)*unit,oy+(bottom+.5)*unit];
  }
  function drawGain(r,score){
    const origin=groups.get(r.city).c,side=square*z/ground(origin[1]);
    if(!showGain||!score.added||side<.55)return;
    const [ox,oy]=xy(...origin),gap=side>5?Math.min(2,side*.12):0;
    const width=side-gap;
    ctx.fillStyle=side>5?'rgba(255,206,92,.35)':'rgba(255,206,92,.52)';
    for(const cell of score.cells){
      const i=Math.round(cell/stride),j=cell-i*stride;
      const x=ox+i*side-width/2,y=oy+j*side-width/2;
      if(x>W||y>H||x<-width||y<-width)continue;
      ctx.fillRect(x,y,width,width);
    }
  }
  function paint(){
    frame=0;if(!cv?.isConnected||!rows.length)return;
    if(gridDirty)drawBase();
    ctx.drawImage(layer,0,0,W,H);
    const top=rows[step-1];
    const set=selected?[top]:rows.slice(0,step);
    const pad=radius/ground(cy),dx=W/(2*z)+pad,dy=H/(2*z)+pad;
    const rect=[cx-dx,cy-dy,cx+dx,cy+dy],visible=set.filter(r=>inside(r.box,rect));
    if(mode==='fog'){
      const f=shadow.getContext('2d');
      f.globalCompositeOperation='source-over';f.clearRect(0,0,W,H);
      const gradient=f.createLinearGradient(0,0,0,H);
      gradient.addColorStop(0,'rgba(9,19,31,.82)');gradient.addColorStop(1,'rgba(6,14,27,.90)');
      f.fillStyle=gradient;f.fillRect(0,0,W,H);
      f.globalCompositeOperation='destination-out';f.strokeStyle='#000';f.lineJoin=f.lineCap='round';
      f.lineWidth=Math.max(5,pad*z*2);f.beginPath();
      for(const r of visible)path(f,r);
      f.stroke();ctx.drawImage(shadow,0,0,W,H);
    }
    if(visible.includes(top))drawGain(top,scores[step-1]);
    ctx.lineCap=ctx.lineJoin='round';
    for(const run of visible){
      ctx.beginPath();path(ctx,run);
      ctx.strokeStyle=mode==='heat'?'rgba(255,129,82,.19)':mode==='fog'?'rgba(105,243,197,.52)':'rgba(80,209,246,.50)';
      ctx.lineWidth=mode==='heat'?5:clamp(1.2+z*3,1.2,3.4);ctx.stroke();
    }
    if(top&&(showLatest||selected||playTimer)&&visible.includes(top)){
      ctx.beginPath();path(ctx,top);ctx.strokeStyle='#08141f';ctx.lineWidth=4.5;ctx.stroke();
      ctx.strokeStyle='#ffbf68';ctx.lineWidth=2.6;ctx.stroke();
      const [sx,sy]=xy(...top.parts.at(-1).at(-1));
      ctx.beginPath();ctx.arc(sx,sy,4,0,2*Math.PI);ctx.fillStyle='#fff';ctx.fill();ctx.stroke();
    }
    pins=[];
    if((!area&&!selected)&&z<.006){
      ctx.font='600 12px -apple-system,sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';
      for(const k of new Set(set.map(r=>r.city))){
        const rs=set.filter(r=>r.city===k),[x,y]=xy(...midpoint(union(rs)));
        if(x<-10||x>W+10||y<-10||y>H+10)continue;
        const s=name(k)+'  '+rs.length,w=ctx.measureText(s).width+22;
        let a=clamp(x-w/2,1,W-w-1),b=clamp(y-33,2,H-28);
        for(let j=0;j<12&&pins.some(p=>inside(p.b,[a,b,a+w,b+26]));j++)b+=b>H-65?-58:29;
        ctx.strokeStyle='#78edc1';ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(a+w/2,b+12);ctx.stroke();
        ctx.fillStyle='#143d38';ctx.beginPath();ctx.roundRect(a,b,w,25,8);ctx.fill();ctx.stroke();
        ctx.fillStyle='#aafbe0';ctx.fillText(s,a+w/2,b+13);pins.push({b:[a,b,a+w,b+25],k});
      }
    }
    const measure=100*ground(cy)/z,power=10**Math.floor(Math.log10(measure));
    const meters=power*(measure>=5*power?5:measure>=2*power?2:1);
    el('mapScale').textContent=meters>=1000?(meters/1000)+' km':meters+' m';
    el('mapScale').style.width=(meters*z/ground(cy))+'px';
  }
  function draw(reset=false){
    if(reset)gridDirty=true;
    if(!frame)frame=requestAnimationFrame(paint);
  }
  function fit(what){
    if(!rows.length)return;
    const points=rows.map(r=>midpoint(r.box));
    let view=rows;
    if(what==='core'){
      const x=median(points.map(p=>p[0])),y=median(points.map(p=>p[1]));
      view=rows.filter((r,i)=>Math.hypot(points[i][0]-x,points[i][1]-y)*ground(y)<5500);
      if(!view.length)view=rows;
    }
    if(what==='last'||selected)view=[rows[step-1]];
    const focusGain=what==='gain'&&scores[step-1].added;
    const b=focusGain?gainBox(rows[step-1],scores[step-1]):union(view);[cx,cy]=midpoint(b);
    const pad=(focusGain?240:(radius+190)*2)/ground(cy);
    z=clamp((focusGain ? .72 : .86)*Math.min(W/(b[2]-b[0]+pad),H/(b[3]-b[1]+pad)),.000008,2);
    draw(true);
  }
  function resize(){
    if(!cv?.isConnected||!cv.clientWidth||!cv.clientHeight)return;
    W=cv.clientWidth;H=cv.clientHeight;ratio=clamp(devicePixelRatio||1,1,2);
    for(const c of [cv,layer,shadow]){
      c.width=Math.round(W*ratio);c.height=Math.round(H*ratio);
      c.getContext('2d').setTransform(ratio,0,0,ratio,0,0);
    }
    fit(area?'core':'all');
  }
  function zoom(scale,x=W/2,y=H/2){
    const prior=z;z=clamp(z*scale,.000008,2.5);
    cx+=(x-W/2)*(1/prior-1/z);cy+=(y-H/2)*(1/prior-1/z);draw(true);
  }
  function gestures(){
    const touches=new Map();
    let moved=false;
    function center(){
      const [p,q]=touches.values();
      return q?[(p[0]+q[0])/2,(p[1]+q[1])/2,Math.hypot(p[0]-q[0],p[1]-q[1])]:p;
    }
    const pos=e=>{const b=cv.getBoundingClientRect();return [e.clientX-b.left,e.clientY-b.top]};
    cv.onpointerdown=e=>{cv.setPointerCapture(e.pointerId);touches.set(e.pointerId,pos(e));moved=touches.size>1};
    cv.onpointermove=e=>{
      if(!touches.has(e.pointerId))return;
      const a=center();touches.set(e.pointerId,pos(e));const b=center();
      cx-=(b[0]-a[0])/z;cy-=(b[1]-a[1])/z;
      if(a[2]&&b[2])zoom(b[2]/a[2],b[0],b[1]);
      moved=true;draw(true);
    };
    cv.onpointerup=e=>{
      touches.delete(e.pointerId);
      if(moved)return;
      const [x,y]=pos(e),pin=pins.find(p=>inside([x,y,x,y],p.b));
      if(pin){el('region').value=pin.k;el('region').onchange()}
    };
    cv.onpointercancel=e=>touches.delete(e.pointerId);
    cv.onwheel=e=>{e.preventDefault();zoom(Math.exp(-clamp(e.deltaY,-240,240)*.002),...pos(e))};
    cv.ondblclick=e=>zoom(1.8,...pos(e));
    cv.onkeydown=e=>{
      if(e.code==='Space'){e.preventDefault();play()}
      if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();jump(step+(e.key==='ArrowLeft'?-1:1))}
    };
  }
  function stop(){
    clearInterval(playTimer);playTimer=0;
    if(el('playMap')){el('playMap').textContent='▶ 回放';story()}
  }
  function jump(i,continuePlay=false){
    if(!continuePlay)stop();
    step=clamp(i,1,rows.length);
    el('timeline').value=String(step);el('mapSingle').value=String(step);
    const r=rows[step-1],a=scores[step-1];
    el('reveal').textContent=display(a.all);
    el('addedArea').textContent=addedLabel(a.added);
    el('compactGain').textContent=(a.prior?'本次新增':'首次点亮')+'约 '+addedLabel(a.added).replace(/^\+/,'');
    el('gainTitle').textContent=a.prior?'本次新增 · 估算':'本区首条轨迹';
    el('gainNote').textContent=!a.prior?
      '本区暂无更早的 GPS 记录。以本次点亮的 '+a.added.toLocaleString('zh-CN')+' 格为起点。':
      '对照本区此前 '+a.prior+' 条轨迹，'+(a.added?
        '新点亮 '+a.added.toLocaleString('zh-CN')+' 格。':'本次经过的格子都曾点亮。');
    el('focusGain').disabled=!a.added;
    el('focusGain').hidden=!a.added;
    el('showGain').disabled=!a.added;
    el('runDay').textContent=r.date+' · '+name(r.city)+' · '+km([r],2);
    el('runIndex').textContent=step+' / '+rows.length;
    el('backRun').disabled=step<=1;el('nextRun').disabled=step===rows.length;
    refreshDetail();
    story();
    if(selected)fit('last');else draw();
  }
  function refreshDetail(){
    const row=rows[step-1],button=el('mapDetail');
    if(row&&button)button.hidden=!bridge.canOpen(row.id);
  }
  function story(){
    el('story').textContent=selected?'单次路线 · 累计统计截至该次':
      '时间轴累计'+(showLatest||playTimer?' · 橙色为当前跑步':'');
  }
  function play(){
    if(playTimer)return stop();
    selected=false;el('justOne').checked=false;
    if(step===rows.length)jump(1);
    fit(area?'core':'all');
    el('playMap').textContent='Ⅱ 暂停';
    playTimer=setInterval(()=>{
      if(step<rows.length)jump(step+1,true);
      if(step===rows.length)stop();
    },Number(el('speedMap').value));
    story();
  }
  const periodOk365=day=>(Date.parse(raw.end)-Date.parse(day))/86400000<365;
  function periodOk(day){
    return period==='all'||(period==='365'?periodOk365(day):day.startsWith(period));
  }
  function choose(latest=false, keep=0){
    stop();
    const eligible=runs.filter(r=>periodOk(r.date));
    const cities=new Map();
    for(const r of eligible)cities.set(r.city,(cities.get(r.city)||0)+1);
    const codes=[...cities].sort((a,b)=>b[1]-a[1]);
    el('atlasPicker').hidden=!eligible.length||Boolean(pendingId);
    if(!eligible.length||pendingId){
      rows=[];scores=[];step=0;
      el('region').replaceChildren(new Option('无可用轨迹',''));
      el('mapData').hidden=true;el('noGps').hidden=false;
      el('gpsAll').hidden=!runs.length;
      el('gpsDevices').hidden=Boolean(runs.length)&&!pendingId;
      el('gpsBack').hidden=!pendingId||!bridge.canOpen(pendingId);
      el('gpsTitle').textContent=pendingId?'这次跑步暂时没有可用的 GPS':'本时段暂无可绘制的跑步轨迹';
      el('gpsHint').textContent=pendingId?'定位可能尚未同步或未采集。本次新增面积暂时无法估算，轨迹补齐后会自动显示。':
        runs.length?'切换到全部记录，查看其他时段的探索足迹。':
        raw.total?'已有 '+raw.total+' 次跑步记录，尚无可用的佳明定位。室内跑和缺少 GPS 的记录不补画路线。':
        '首次带 GPS 的佳明跑步同步后，地图会自动点亮。';
      el('mapStatus').textContent=pendingId?'本次没有可用 GPS':'已检查本机 · 本时段没有定位轨迹';return;
    }
    el('mapData').hidden=false;el('noGps').hidden=true;
    const focus=latest&&(eligible.find(r=>r.id===latest)||eligible.at(-1));
    if(focus)area=focus.city;
    else if(area===null||(area&&!cities.has(area)))area=codes[0][0];
    const city=el('region');
    city.replaceChildren(new Option('全部地区 · '+eligible.length+' 次',''));
    for(const [key,n] of codes)city.add(new Option(name(key)+' · '+n+' 次',key));
    city.value=area;
    rows=area?eligible.filter(r=>r.city===area):eligible;
    const count=Object.entries(raw.daily_counts).filter(([day])=>periodOk(day)).reduce((s,[,n])=>s+n,0);
    el('mapStatus').textContent='本机自动更新 · '+eligible.length+' / '+count+' 次有轨迹';
    el('mapStatus').title='约每 15 秒检查新记录。无定位的跑步保留在训练统计中。';
    const distances=Object.entries(raw.daily_distance_m||{}).filter(([d,n])=>periodOk(d)&&Number.isFinite(n));
    el('explained').textContent='所选时段共 '+count+' 次跑步'+(distances.length?'，已知距离 '+(distances.reduce((sum,[,n])=>sum+n,0)/1000).toFixed(1)+' km':'')+'。其中 '+(count-eligible.length)+' 次无可用定位，未绘制。';
    el('routeCount').textContent=rows.length+' 次 · '+km(rows);
    el('topArea').textContent=area?name(area):codes.length+' 个地区';
    el('terrainNote').textContent=area&&!groups.get(area).reference?'此区暂缺街道底图，按真实坐标绘制':'© OpenStreetMap 贡献者 · Geofabrik · Natural Earth';
    scores=coverage(rows,radius);
    el('timeline').max=String(rows.length);
    const single=el('mapSingle');single.replaceChildren();
    for(let i=rows.length-1;i>=0;i--)single.add(new Option(rows[i].date+' · '+km([rows[i]],2)+' · #'+(i+1),String(i+1)));
    const uniqueDays=new Set(rows.map(r=>r.date)).size;
    const seen=scores.filter(s=>s.added>0).length;
    const awards=[['出发',1,rows.length,'次'],['探索者',10,seen,'次开新区'],['常跑客',30,uniqueDays,'天'],['百次跑',100,rows.length,'次'],['探路家',100,Number(display(scores.at(-1).all)),'km²']];
    el('badges').replaceChildren();
    for(const [badge,target,value,unit] of awards){
      const span=document.createElement('span');
      span.textContent=(value>=target?'✦ ':'◇ ')+badge;
      span.title=value+' / '+target+' '+unit;span.className=value>=target?'earned':'';
      el('badges').append(span);
    }
    el('milestone').textContent=uniqueDays+' 个跑步日 · '+seen+' 次点亮新格子';
    const best=scores.reduce((n,s)=>Math.max(n,s.added),0);
    el('maxGain').textContent=best?'查看单次最多 '+addedLabel(best):'本时段没有新格子';
    el('maxGain').disabled=!best;
    jump(focus?rows.indexOf(focus)+1:keep||rows.length);
    resize();fit(latest?'last':area?'core':'all');
  }
  function setMode(which){
    mode=which;
    document.querySelectorAll('[data-map]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.map===which)));
    if(!cv?.isConnected)return;
    el('legendMap').textContent=mode==='heat'?'叠加越亮，经过越频繁':mode==='fog'?'沿途点亮 · 未探索区域覆盖迷雾':'蓝色为累计足迹';
    draw();
  }
  function render(latest=false){
    const holder=el('mapHolder');
    holder.innerHTML=`
    <div class="atlas">
      <div id="atlasPicker" class="atlas-select"><select id="region" aria-label="选择地区"></select><select id="period" aria-label="时间范围"></select>
      <button id="findLast" class="outline">定位最近一次</button>
      <button id="infoMap" class="link">计算说明</button></div>
      <div id="noGps" class="panel empty" hidden><h2 id="gpsTitle"></h2><p id="gpsHint"></p>
        <button class="outline" id="gpsBack">返回训练详情</button><button class="outline" id="gpsAll">查看全部记录</button>
        <button class="primary" id="gpsDevices">查看设备与同步</button>
        <button class="link" id="gpsInfo">地图怎样更新？</button></div>
      <div id="mapData">
        <div class="atlas-canvas">
          <canvas id="map" tabindex="0" aria-label="跑步地图，拖动平移，滚轮缩放，方向键逐次查看"></canvas>
          <div class="atlas-caption"><strong id="topArea"></strong><span id="routeCount"></span><small id="legendMap"></small><small id="compactGain"></small></div>
          <div class="atlas-zoom"><button id="plusMap" aria-label="放大">＋</button><button id="minusMap" aria-label="缩小">−</button><button id="wholeMap">全域</button><button id="coreMap">常跑区</button></div>
          <div class="atlas-scale"><span id="mapScale"></span><small id="terrainNote"></small></div>
        </div>
        <div class="atlas-stats">
          <div class="atlas-last">
            <select id="mapSingle" aria-label="按时间选择单次跑步"></select>
            <div class="atlas-gain">
              <small id="gainTitle"></small><b id="addedArea"></b>
              <p id="gainNote"></p>
              <button class="link" id="focusGain">看看新区域 ›</button>
            </div>
            <div class="row"><label><input type="checkbox" id="justOne"> 只看这次</label>
              <button class="link" id="mapDetail">训练复盘 ›</button></div>
          </div>
          <div class="atlas-sum"><small>这一时段累计点亮 · 截至本次估算</small>
            <p class="atlas-total"><b id="reveal"></b> km²</p>
            <small id="milestone"></small>
          </div>
          <details><summary>探索成就</summary>
            <div id="badges"></div><button class="outline" id="maxGain"></button>
          </details>
          <details class="atlas-options"><summary>地图显示设置</summary>
            <small>点亮半径</small>
            <div id="radius" class="switch" aria-label="点亮半径">${[150,350,700].map(n=>'<button data-radius="'+n+'" aria-pressed="'+(n===radius)+'">'+n+' m</button>').join('')}</div>
            <label><input type="checkbox" id="showGain"> 用金色标出新区域</label>
            <label><input type="checkbox" id="latestLine" checked> 高亮当前路线</label>
            <p id="explained" class="small muted"></p>
          </details>
        </div>
        <div class="atlas-time"><div class="row"><strong id="runDay"></strong><small id="story"></small><small id="runIndex"></small></div>
          <div class="atlas-line"><button class="primary" id="playMap">▶ 回放</button>
          <button id="backRun" aria-label="上一次">‹</button><input type="range" id="timeline" min="1" value="1" aria-label="探索时间轴"><button id="nextRun" aria-label="下一次">›</button>
          <select id="speedMap" aria-label="回放速度"><option value="750">慢速</option><option value="250" selected>常速</option><option value="80">快速</option></select></div>
        </div>
      </div>
    </div>`;
    cv=el('map');ctx=cv.getContext('2d');
    layer=document.createElement('canvas');shadow=document.createElement('canvas');geo=layer.getContext('2d');
    const p=el('period');p.add(new Option('近 365 天','365'));p.add(new Option('全部记录','all'));
    for(const m of [...new Set(runs.map(r=>r.date.slice(0,7)))].reverse())p.add(new Option(m.replace('-',' 年 ')+' 月',m));
    if(![...p.options].some(o=>o.value===period))period='365';
    p.value=period;
    const reset=()=>{selected=false;el('justOne').checked=false};
    el('region').onchange=()=>{reset();area=el('region').value;choose()};
    p.onchange=()=>{reset();pendingId='';period=p.value;choose()};
    el('findLast').onclick=()=>{reset();pendingId='';period='all';p.value=period;choose(true)};
    el('gpsBack').onclick=()=>bridge.open(pendingId);
    el('gpsAll').onclick=()=>{p.value='all';p.onchange()};
    el('gpsDevices').onclick=()=>bridge.devices();
    el('gpsInfo').onclick=()=>bridge.help();
    el('infoMap').onclick=()=>bridge.help();
    el('coreMap').onclick=()=>{reset();story();fit('core')};
    el('wholeMap').onclick=()=>{reset();story();fit('all')};
    el('plusMap').onclick=()=>zoom(1.55);el('minusMap').onclick=()=>zoom(1/1.55);
    el('playMap').onclick=play;el('speedMap').onchange=()=>{if(playTimer){stop();play()}};
    el('timeline').oninput=e=>jump(Number(e.target.value));
    el('backRun').onclick=()=>jump(step-1);el('nextRun').onclick=()=>jump(step+1);
    el('mapSingle').onchange=e=>{jump(Number(e.target.value));fit('last')};
    el('justOne').onchange=e=>{stop();selected=e.target.checked;jump(step);fit(selected?'last':'all')};
    el('latestLine').checked=showLatest;
    el('latestLine').onchange=e=>{showLatest=e.target.checked;story();draw()};
    el('showGain').checked=showGain;
    el('showGain').onchange=e=>{showGain=e.target.checked;draw()};
    el('focusGain').onclick=()=>{
      stop();showGain=true;el('showGain').checked=true;
      story();fit('gain');
    };
    el('mapDetail').onclick=()=>bridge.open(rows[step-1].id);
    el('maxGain').onclick=()=>{
      const best=scores.reduce((best,s)=>s.added>best.added?s:best);
      jump(scores.indexOf(best)+1);fit('last');
    };
    el('radius').querySelectorAll('button').forEach(b=>b.onclick=()=>{
      radius=Number(b.dataset.radius);
      el('radius').querySelectorAll('button').forEach(c=>c.setAttribute('aria-pressed',String(c===b)));
      choose(false,step);
    });
    gestures();reset();choose(latest);setMode(mode);
    observer=new ResizeObserver(()=>{if(cv.clientWidth!==W||cv.clientHeight!==H)resize()});
    observer.observe(cv);
  }
  function detach(){
    stop();observer?.disconnect();cancelAnimationFrame(frame);frame=0;cv=null;
  }
  function close(){mount++;detach();incoming=false;clearInterval(tick);document.removeEventListener('visibilitychange',poll)}
  async function load(update=false){
    if(incoming)return;
    const own=mount;incoming=true;
    const status=el('mapStatus');
    try{
      if(update){
        const info=await bridge.api('tracks/version');
        if(own!==mount)return;
        if(cv?.isConnected&&raw?.version===info.version){
          if(status.dataset.error){delete status.dataset.error;status.textContent='已连接 · 本机自动更新'}
          return;
        }
        status.textContent='发现同步变化，正在更新…';
      }
      const [doc,terrain]=await Promise.all([bridge.api('tracks'),base||bridge.api('basemap')]);
      if(own!==mount)return;
      const old=raw?new Set(raw.runs.map(r=>r.id)):null;
      const fresh=old&&doc.runs.filter(r=>!old.has(r.id));
      // When explicitly inspecting a single run, never silently substitute a
      // different run's gain if the selected GPS is missing or still syncing.
      const requested=pendingId||(update&&selected&&rows[step-1]?.id);
      base=terrain;detach();decode(doc);
      const focus=requested?runs.find(r=>r.id===requested):fresh?.at(-1);
      pendingId=requested&&!focus?requested:'';
      if(focus&&!periodOk(focus.date))period=periodOk365(focus.date)?'365':'all';
      delete status.dataset.error;render(focus?.id);
      if(requested&&focus&&el('justOne')){
        selected=true;el('justOne').checked=true;jump(step);fit('last');
      }
      // Even the first snapshot can be newer than the dashboard opened earlier.
      const revised=old&&old.size+fresh.length>runs.length;
      await bridge.changed(revised?0:fresh?.length||0);
    }catch(e){
      if(own!==mount)return;
      if(!cv?.isConnected)detach();
      status.textContent='读取失败 · 自动重试中';status.dataset.error='1';
      if(!cv?.isConnected)el('mapHolder').textContent='本机地图暂时不可用，请检查同步状态或重新启动 Trimate。';
    }finally{if(own===mount)incoming=false}
  }
  function poll(){if(!document.hidden)load(true)}
  function open(conn,which){
    close();bridge=conn;pendingId=conn.requestedId||'';setMode(which);
    if(!raw)area=null;
    el('mapStatus').textContent='正在读取本机 GPS…';
    el('mapHolder').innerHTML='<div class="empty panel atlas-wait"><h2>正在整理跑步轨迹</h2><p>第一次打开需要解析本机的佳明记录，之后只处理发生变化的轨迹。</p></div>';
    load();tick=setInterval(poll,15000);document.addEventListener('visibilitychange',poll);
  }
  return {open,close,setMode,refreshDetail};
})();
