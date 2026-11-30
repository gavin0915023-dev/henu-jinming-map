import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createCampusRouter,routeProgress} from '../routing.js';
import {prepareWalkingMap,createWalkingSpace,contains} from '../walking-space.js';
import {classTrip,createCampusLife,periodStart} from '../campus-life.js';
import {campusEntrances as E,campusWalkLinks} from '../navigation-anchors.js';
import {groundGuide,alongPath,bridgeApproaches,bridgeRideStart} from '../campus-path.js';
import {bridgeDeck} from '../field-ground.js';
import {bicycle,trafficHit} from '../campus-bike.js';
import {streetLamps} from '../campus-lamps.js';
const src=JSON.parse(await readFile(new URL('../assets/campus.json',import.meta.url)));
const {data,space}=prepareWalkingMap(src),router=createCampusRouter(data,{space,walkLinks:campusWalkLinks});
const d=(p,q)=>Math.hypot(p[0]-q[0],p[1]-q[1]),ok=(n,c)=>{assert(c,n);console.log('PASS',n);};
const start=E[classTrip.from],end=E[classTrip.to],route=router.findRoute(start,end,{metric:'distance'});
const tiny=createCampusRouter({road:[[[[0,0],[100,0]],8,'','primary'],[[[0,0],[50,24],[100,0]],3,'','footway']]});
ok('A* minimises metres rather than highway preference',tiny.findRoute([0,0],[100,0]).distance>100&&tiny.findRoute([0,0],[100,0],{metric:'distance'}).distance===100);
ok('Dorm 12 uses its own south road, and the route reaches the teaching building without crossing obstacles',
  data.building.some(b=>b[4]==='712688860'&&b[3]==='学十二公寓')&&route.distance>500&&d(route.points[0],start)<.1&&d(route.points.at(-1),end)<.1&&route.points.slice(1).every((p,i)=>space.clear(p,route.points[i])));
assert.equal(router.findRoute(end,start,{metric:'distance'}).distance,route.distance);
const path=[[0,0],[0,-8],[15,-8]],guide=groundGuide(path,routeProgress(path,0,-4),1);
ok('Ground guidance advances around the corner, hides off route and disappears at arrival',
  guide.some(p=>p.yaw===0)&&guide.some(p=>p.yaw>1.5)&&!groundGuide(path,routeProgress(path,100,100),0).length&&!groundGuide(path,routeProgress(path,15,-8),0).length);

const world=createCampusLife(data,space,router),[bus]=world.buses;
world.setRunning(false);const advance=sec=>{for(let i=0;i<sec*4;i++)world.update(.25);};
ok('42 walkers and two autonomous buses; both mapped running tracks are reachable',world.people.length===42&&world.buses.length===2&&world.tracks.length===2);
const circuit=world.circuit;
ok('The four-stop bus circuit closes inside campus, including both sides of the vehicle',
  circuit.stops.length===4&&d(circuit.points[0],circuit.points.at(-1))<.01&&
  Array.from({length:Math.ceil(circuit.length)},(_,i)=>alongPath(circuit.points,i)).every(p=>
    contains(p.x,p.z,data.boundary)&&[-1,1].every(s=>!space.blocked(p.x+s*Math.cos(p.yaw),p.z+s*Math.sin(p.yaw)))));
const b0=bus.distance;advance(22);ok('A bus leaves its stop and obeys its speed limit',bus.distance>b0+30&&bus.speed<=7.3);
advance(1650);
ok('Lunch visitors finish at distinct points close to dining doors',world.people.filter(a=>a.state==='eat').length>=32&&world.people.filter(a=>a.state==='eat').every(a=>d([a.x,a.z],a.cafe)<.15));
const before=world.people.map(p=>[p.x,p.z]);world.setTime(periodStart.sunset);advance(1);
ok('Changing the hour replans in place, without teleporting crowds',world.people.every((a,i)=>d([a.x,a.z],before[i])<3.5));
advance(1950);ok('Evening runners actually enter the two closed track circuits',world.people.every(a=>{const p=alongPath(a.track.path,a.distance);return a.onTrack&&a.state==='jog'&&d([a.x,a.z],[p.x,p.z])<.01;}));
world.setTime(periodStart.night);advance(2400);
ok('Runners exit via the gate and return to their dorms; both buses stop for the night',
  world.people.every(a=>!a.visible&&a.state==='rest'&&d([a.x,a.z],a.home)<.15)&&world.buses.every(b=>b.state==='parked'&&b.speed===0));
world.setTime(329.8);world.setRunning(true);advance(1);assert.equal(world.period,'morning');
world.setTime(1199.8);advance(1);assert.equal(world.period,'night');
ok('The simulated clock crosses dawn and night and all 135 lamps stay on campus',streetLamps(data).length===135&&streetLamps(data).every(l=>contains(l.x,l.z,data.boundary)));

const flat={height:()=>0,clear:()=>true},run=(b,secs,input,hz=60)=>{for(let i=0;i<Math.round(secs*hz);i++)b.update(1/hz,input);};
function build(env,x=0,z=0,yaw=0){const b=bicycle(env);assert(b.mount(x,z,yaw));return b;}
const b1=build(flat),b2=build(flat);run(b1,3,{pedal:1,steer:.35},30);run(b2,3,{pedal:1,steer:.35},120);
ok('Fixed-step acceleration and steering agree at 30 and 120 FPS',b1.state.x>.5&&Math.abs(b1.state.x-b2.state.x)<1e-7&&Math.abs(b1.state.speed-b2.state.speed)<1e-7);
const up=build({...flat,height:(x,z)=>-.07*z}),down=build({...flat,height:(x,z)=>.07*z});run(up,3,{pedal:1});run(down,3,{pedal:1});
ok('Front and rear wheel probes change acceleration on grades',up.state.grade>.06&&down.state.grade<-.06&&down.state.speed>up.state.speed+1.8);
const roll=build({...flat,height:(x,z)=>.07*z});run(roll,2,{});assert(roll.state.speed>.9);run(down,2,{brake:1});assert.equal(down.state.speed,0);
const fence=createWalkingSpace({walls:[[[-3,-8.015],[3,-8.015],[3,-8],[-3,-8]]]});
const block=build({height:()=>.75,clear:fence.clear});run(block,7,{pedal:1},20);
ok('Swept wheel/handlebar rays stop at a 1.5 cm fence and report one impact',block.state.hits===1&&block.state.speed===0&&block.state.z> -7.23&&block.state.z< -7);
const fake={people:[],buses:[{x:0,z:0,yaw:Math.PI/2}]};assert(trafficHit([-4,0],[-2.8,0],fake));assert(!trafficHit([0,2],[0,1.6],fake));
const deck=bridgeDeck(data.field),ramps=bridgeApproaches(deck);
for(const r of ramps){const [a,b,c,e]=r.face,mid=(p,q)=>[(p[0]+q[0])/2,(p[2]+q[2])/2];const top=mid(a,b),low=mid(c,e);
  const lerp=t=>top.map((x,i)=>x*t+low[i]*(1-t));assert(Math.abs(r.height(...lerp(.2))-.811)<.002);assert(Math.abs(r.height(...lerp(.8))-.994)<.002);
  const v=lerp(.45),probe=build({height:(x,z)=>r.height(x,z)??.75,clear:space.clear},...v,Math.atan2(top[0]-low[0],low[1]-top[1]));assert(probe.state.grade>.05);
}
const [bx,bz,yaw]=bridgeRideStart(ramps,data.road),trial=build({clear:space.clear,height:(x,z)=>ramps[0].height(x,z)??ramps[1].height(x,z)??(space.onDeck(x,z)?1.055:.75)},bx,bz,yaw);
let maxGrade=0,minGrade=0;for(let i=0;i<560;i++){trial.update(1/60,{pedal:1});maxGrade=Math.max(maxGrade,trial.state.grade);minGrade=Math.min(minGrade,trial.state.grade);}
ok('The playable bridge approach stays on a carriageway and crosses uphill, deck and downhill',
  data.road.filter(r=>r[4]&&r[2]==='九章路').some(r=>r[0].some(p=>Math.abs((p[0]-bx)*Math.cos(yaw)+(p[1]-bz)*Math.sin(yaw))<.65))&&
  trial.state.travel>40&&maxGrade>.05&&minGrade<-.05&&trial.state.hits===0);
console.log(JSON.stringify({tripMetres:route.distance,tripMinutes:route.minutes,busLoopMetres:Math.round(circuit.length),actors:world.people.length+world.buses.length,trackLengths:world.tracks.map(t=>Math.round(t.length)),lamps:streetLamps(data).length}));
