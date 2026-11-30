import {createCampusRouter,cumulativeDistances} from './routing.js';
import {campusEntrances as E} from './navigation-anchors.js';
import {contains} from './walking-space.js';
import {runningTracks,inset} from './running-tracks.js';
import {alongPath} from './campus-path.js';

export const periodStart={morning:450,noon:720,sunset:1050,night:1320};
export const minutesPerSecond=.25;
export const periodAt=m=>m<330||m>=1200?'night':m<660?'morning':m<1020?'noon':'sunset';
export const clockLabel=m=>[Math.floor(m/60),Math.floor(m%60)].map(n=>String(n).padStart(2,'0')).join(':');
export const classTrip={from:'b-712688860',to:'teaching'};
const gap=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
const caf=['nanyuan','beiyuan','jiaoyuan'].map(k=>E[k]),classes=['library','teaching','software','education','cs','civil'].map(k=>E[k]);
const uniform=['#31817c','#d3955e','#ae6380','#486c99','#73905d','#ae755b','#7083a4','#a79760'];
const skins=['#e5bc9c','#c99271','#edc9ac','#bc8b70'];
const seq=steps=>a=>{for(const rule of steps){const v=rule(a);if(v)return v;}};
// A priority selector: each guarded leaf provides a destination and arrival action.
const routine=seq([
  a=>a.period==='night'&&{target:a.home,done:'rest',speed:1.36},
  a=>a.period==='sunset'&&a.track&&{target:a.track.gate,done:'jog',speed:1.76},
  a=>a.club&&a.track&&{target:a.track.gate,done:'stroll',speed:1.2},
  a=>a.period==='noon'&&{target:a.cafe,done:'eat',speed:1.50},
  a=>({target:a.outbound?a.school:a.home,done:'visit',speed:1.34})
]);

function tracksFor(data,space,router){
  const tracks=[];
  for(const t of runningTracks(data.sport).tracks){
    const lap=inset(t.outer,3.1);
    if(lap.some((a,i)=>!space.clear(a,lap[(i+1)%lap.length])))continue;
    // Enter at a point reachable from a street, not by cutting across the stands.
    const entries=lap.map((p,i)=>({p,i,q:router.roadsideFor(...p)}))
      .filter(v=>v.q&&space.clear(v.p,v.q)).sort((a,b)=>gap(a.p,a.q)-gap(b.p,b.q));
    const entry=entries.find(v=>router.findRoute(v.q,v.p));
    if(!entry)continue;
    const path=[...lap.slice(entry.i),...lap.slice(0,entry.i+1)];
    tracks.push({gate:path[0],path,length:cumulativeDistances(path).at(-1)});
  }
  return tracks;
}

export function shuttleCircuit(data,space){
  // The fifth road field marks a bridge. Determine campus membership spatially.
  const roads=[];
  for(const [p,w,name,kind] of data.road){
    if(w<5||!['service','residential','unclassified','tertiary'].includes(kind))continue;
    for(let i=1;i<p.length;i++)if(contains(...p[i-1],data.boundary)&&contains(...p[i],data.boundary))
      roads.push([[p[i-1],p[i]],w,name,kind]);
  }
  if(!roads.length)return null;
  const busRouter=createCampusRouter({road:roads},{space,joinGaps:false,attachSlack:.02});
  const stops=[[-260,-208],[200,-205],[200,105],[-260,100]].map(p=>busRouter.roadsideFor(...p));
  if(stops.some(p=>!p))return null;
  const points=[],indices=[];
  for(let i=0;i<stops.length;i++){
    const leg=busRouter.findRoute(stops[i],stops[(i+1)%stops.length],{metric:'distance'});
    if(!leg?.distance)return null;
    indices.push(points.length?points.length-1:0);
    points.push(...(i?leg.points.slice(1):leg.points));
  }
  const cum=cumulativeDistances(points);
  return {points,stops:indices.map(i=>cum[i]),length:cum.at(-1)};
}

export function createCampusLife(data,space,router,{count=42,period='noon',seed=31217}={}){
  let tick=0,roundRobin=0,minutes=periodStart[period],running=true,plans=0;
  const rand=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);
  const tracks=tracksFor(data,space,router),circuit=shuttleCircuit(data,space),people=[],buses=[],cache=new Map();
  const homes=data.building.filter(r=>r[5]&&r[2]==='dorm').map(([p])=>{
    const x=p.reduce((n,v)=>n+v[0],0)/p.length,z=p.reduce((n,v)=>n+v[1],0)/p.length;
    return router.roadsideFor(x,z);
  }).filter(p=>p&&!space.blocked(...p));
  if(!homes.length)homes.push(E[classTrip.from]);
  function path(a,b){
    const key=a.join(',')+'>'+b.join(',');
    if(!cache.has(key)){
      const route=router.findRoute(a,b);plans++;
      if(cache.size>=192)cache.delete(cache.keys().next().value);
      cache.set(key,route?.points??null);
    }
    return cache.get(key);
  }
  const place=(a,p)=>Object.assign(a,alongPath(p,a.distance));
  function begin(a,p,done,speed){
    a.path=p;a.distance=0;a.done=done;a.speed=speed*a.pace;a.state='walk';a.visible=true;a.wait=0;
  }
  function plan(a){
    const order=routine(a);a.pending=false;a.visible=true;
    if(a.onTrack){
      if(order.done==='jog'||order.done==='stroll'){a.state=order.done;a.speed=(a.state==='jog'?2.65:1.2)*a.pace;return;}
      a.state='leave-track';a.speed=1.8*a.pace;return;
    }
    const points=path([a.x,a.z],order.target);
    if(points){begin(a,points,order.done,order.speed);return;}
    a.state='wait';a.speed=0;a.wait=20+9*a.pace;
  }
  function arrived(a){
    a.state=a.done;a.speed=0;a.path=null;
    if(a.done==='jog'||a.done==='stroll'){a.onTrack=true;a.distance=0;a.speed=(a.done==='jog'?2.65:1.2)*a.pace;}
    if(a.done==='rest')a.visible=false;
    if(a.done==='visit'){a.wait=8+a.pace*8;a.outbound=!a.outbound;}
    if(a.done==='eat')a.yaw+=.46;
  }
  for(let i=0;i<count;i++){
    const home=homes[i%homes.length],school=classes[i%classes.length],track=tracks[i%Math.max(1,tracks.length)];
    const door=i%4===0?caf[i%3]:[...caf].sort((a,b)=>gap(home,a)-gap(home,b))[0];
    const angle=i*2.39996,radius=.85+.48*(i%7),spot=[door[0]+radius*Math.cos(angle),door[1]+radius*Math.sin(angle)];
    const cafe=space.clear(door,spot)?spot:door;
    const a={id:i,kind:'person',shirt:uniform[i%uniform.length],skin:skins[i%skins.length],scale:.90+.20*rand(),
      pace:.86+.30*rand(),phase:rand()*6.28,home,school,track,cafe,club:i%7===0,outbound:true,period,
      x:home[0],z:home[1],yaw:0,state:'walk',onTrack:false,pending:true,visible:true,speed:0,distance:0,wait:0};
    // Seed an in-progress day on real paths. Subsequent period changes never respawn anyone.
    if(track&&period!=='night'&&(a.club||period==='sunset'&&i%3===0)){
      a.onTrack=true;a.distance=rand()*track.length;place(a,track.path);plan(a);
    }else{
      const order=routine(a),from=period==='night'?a.cafe:i%5===0&&track?track.gate:(i%2?home:school);
      const p=path(from,order.target);
      if(p){begin(a,p,order.done,order.speed);a.pending=false;a.distance=rand()**.65*cumulativeDistances(p).at(-1);place(a,p);}
    }
    people.push(a);
  }
  if(circuit)for(let i=0;i<2;i++){
    const stop=i*2,d=circuit.stops[stop];
    buses.push({id:count+i,kind:'bus',...alongPath(circuit.points,d),distance:d,next:(stop+1)%4,
      speed:0,wait:2+i*2,phase:0,state:'stop',visible:true,paint:i?'#286b77':'#357b59'});
  }
  function setPeriod(p){
    if(p===period)return;
    period=p;
    for(const a of people){a.period=p;a.pending=true;a.speed=0;a.path=null;}
  }
  function setTime(m){minutes=((m%1440)+1440)%1440;setPeriod(periodAt(minutes));}
  function update(dt,rider){
    if(!(dt>0))return;
    tick+=dt;if(running)setTime(minutes+dt*minutesPerSecond);
    // Bound A* work on a clock change; an agent waits in place until its turn.
    let budget=2;
    for(let i=0;i<people.length&&budget;i++){
      const a=people[roundRobin++%people.length];if(a.pending){plan(a);budget--;}
    }
    for(const a of people){
      if(a.pending)continue;
      const amount=a.speed*dt;a.phase+=amount*(a.onTrack?3.5:4.7);
      if(a.onTrack){
        a.distance+=amount;
        if(a.state==='leave-track'&&a.distance>=a.track.length){
          a.x=a.track.gate[0];a.z=a.track.gate[1];a.onTrack=false;a.pending=true;continue;
        }
        a.distance%=a.track.length;place(a,a.track.path);
      }else if(a.path){
        const total=cumulativeDistances(a.path).at(-1);a.distance=Math.min(total,a.distance+amount);place(a,a.path);
        if(a.distance>=total)arrived(a);
      }else if(a.state==='visit'||a.state==='wait'){
        if((a.wait-=dt)<=0)a.pending=true;
      }
    }
    if(circuit)for(const b of buses){
      if(b.wait>0||b.state==='parked'){
        if(period==='night'){b.state='parked';b.speed=0;continue;}
        b.wait=Math.max(0,b.wait-dt);b.state=b.wait?'stop':'cruise';if(b.wait)continue;
      }
      const remaining=(circuit.stops[b.next]-b.distance+circuit.length)%circuit.length;
      let aheadRoom=Infinity;
      if(rider){
        const dx=rider.x-b.x,dz=rider.z-b.z,c=Math.cos(b.yaw),s=Math.sin(b.yaw);
        const forward=dx*s-dz*c;
        if(forward>0&&forward<17&&Math.abs(dx*c+dz*s)<1.45)aheadRoom=Math.max(0,forward-4.0);
      }
      b.speed=Math.min(7.3,b.speed+1.3*dt,Math.sqrt(2*2.1*Math.min(remaining,aheadRoom)));
      const d=Math.min(remaining,b.speed*dt);b.distance=(b.distance+d)%circuit.length;
      const p=alongPath(circuit.points,b.distance),ahead=alongPath(circuit.points,(b.distance+2)%circuit.length);
      Object.assign(b,p,{yaw:Math.atan2(ahead.x-p.x,p.z-ahead.z)});b.phase+=d/.39;b.state=aheadRoom<1?'yield':'cruise';
      if(remaining-d<.008){b.speed=0;b.wait=6;b.state=period==='night'?'parked':'stop';b.next=(b.next+1)%4;}
    }
  }
  return {people,buses,tracks,circuit,update,setTime,setRunning(v){running=Boolean(v);},
    get minutes(){return minutes;},get period(){return period;},get plans(){return plans;},get elapsed(){return tick;},
    get running(){return running;}};
}
