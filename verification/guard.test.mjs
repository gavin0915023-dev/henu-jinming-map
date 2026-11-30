import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdtemp,mkdir,writeFile,readFile,rm,copyFile,readdir,access} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join,resolve,dirname,basename} from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';
import * as T from '../assets/three.module.min.js';
import {createFrameAssertions} from '../render-assertions.js';
import {advanceRouteWalk,cumulativeDistances} from '../routing.js';
import {createBrowserEvents} from './browser-events.mjs';
import {git,head,checkpoint,baseline,status,workingTree} from '../scripts/guard-git.mjs';

async function fixture(fn){
  const parent=resolve(tmpdir()),dir=await mkdtemp(join(parent,'campus-guard-test-'));
  try{
    git(dir,['init','-q']);
    for(const [key,val] of [['user.name','Guard fixture'],['user.email','guard@example.invalid'],['commit.gpgsign','false'],['core.autocrlf','false'],['core.hooksPath','.unused-hooks']])git(dir,['config','--local',key,val]);
    await mkdir(join(dir,'.campus-guard'));await writeFile(join(dir,'.gitignore'),'.campus-guard/\n');
    const write=(name,data)=>writeFile(join(dir,name),data);
    return await fn(dir,write);
  }finally{
    const target=resolve(dir);assert.equal(dirname(target),parent);assert.match(basename(target),/^campus-guard-test-[a-zA-Z0-9]+$/);
    await rm(target,{recursive:true,force:true,maxRetries:4,retryDelay:100});
  }
}
const commit=(dir,msg)=>{git(dir,['add','-A']);git(dir,['commit','-qm',msg]);return head(dir);};

test('dirty checkpoint is recoverable, clean checkpoint is idempotent, reports preserve staging',()=>fixture(async(dir,write)=>{
  await write('map.txt','baseline\n');await write('old.txt','old\n');const initial=commit(dir,'initial');
  assert.throws(()=>baseline(dir),/没有可用基线/);
  await write('map.txt','staged\n');git(dir,['add','map.txt']);await write('map.txt','user edits\n');
  await write('new.txt','new\n');await rm(join(dir,'old.txt'));await write('.campus-guard/log','ignore');
  const {sha,pending}=checkpoint(dir);assert.notEqual(initial,sha);assert.match(pending,/MM map\.txt/);
  assert.equal(git(dir,['show','HEAD:map.txt']),'user edits\n');assert.equal(git(dir,['show','HEAD:new.txt']),'new\n');
  assert.equal(git(dir,['show','-s','--format=%s',sha]).trim(),'chore(wip): auto-checkpoint before refactor');
  assert.equal(git(dir,['ls-tree','-r','--name-only','HEAD']).trim(),'.gitignore\nmap.txt\nnew.txt');
  assert.deepEqual(checkpoint(dir),{sha,pending:''});assert.equal(baseline(dir),sha);
  await write('map.txt','index version\n');git(dir,['add','map.txt']);await write('map.txt','actual worktree\n');
  await write('data.bin',Buffer.from([0,255,0,192]));const listing=status(dir);
  const tree=workingTree(dir,join(dir,'.campus-guard'));
  assert.equal(status(dir),listing);assert.equal(git(dir,['show',':map.txt']),'index version\n');
  assert.equal(git(dir,['show',tree+':map.txt']),'actual worktree\n');
  assert.deepEqual(git(dir,['show',tree+':data.bin'],{raw:true}),Buffer.from([0,255,0,192]));
  assert.match(git(dir,['diff','--binary',sha,tree]),/GIT binary patch/);
  await write('.git/MERGE_HEAD',initial+'\n');
  assert.throws(()=>checkpoint(dir),/MERGE_HEAD/);assert.equal(head(dir),sha);
}));

function setup(){
  const scene=new T.Scene(),camera=new T.PerspectiveCamera(50,1.5,.1,12000),samples=[];
  const guard=createFrameAssertions({walkExtent:1400,groundExtent:2550,orbitReach:2900,onSample:s=>samples.push(s)});
  const draw=(mode='orbit',time=0)=>guard.inspect({scene,camera,mode,time,width:800,height:600,renderer:'webgl'});
  return {scene,camera,guard,draw,samples};
}
test('the orbital eye may go beyond the ground; the same position cannot be used by a walking camera',()=>{
  const {camera,draw,samples,guard}=setup();camera.position.set(3000,65,-1300);draw();
  assert.equal(samples[0].mode,'orbit');assert.throws(()=>draw('third',10),/CAMERA_BOUNDS camera\.position=.*mode=third frame=2/);
  assert.equal(guard.failed,true);
});
test('all frames check the projection and lens, including frames between scene samples',()=>{
  const {draw,camera}=setup();draw();camera.projectionMatrix.elements[7]=NaN;
  assert.throws(()=>draw('orbit',15),/NONFINITE camera\.projectionMatrix\[7\].*frame=2/);
  const lens=setup();lens.camera.near=0;assert.throws(()=>lens.draw(),/CAMERA_LENS/);
});
test('only live visible instances need valid transforms; mode changes and periodic checks resample them',()=>{
  const {scene,draw,samples}=setup(),mesh=new T.InstancedMesh(new T.BoxGeometry(),new T.MeshBasicMaterial(),2);
  mesh.name='shuttle';mesh.count=1;mesh.instanceMatrix.array[16]=Infinity;scene.add(mesh);
  draw();assert.equal(samples[0].instances,1);mesh.count=2;draw('orbit',50);assert.equal(samples.length,1);
  assert.throws(()=>draw('bike',60),/shuttle#\d+\.instanceMatrix\[16\]/);
  const other=setup();other.scene.add(mesh);mesh.visible=false;other.draw();mesh.visible=true;
  assert.throws(()=>other.draw('orbit',1050),/instanceMatrix\[16\]/);
});
test('a browser console assertion preserves its real one-based location and active phase',()=>{
  const trace=createBrowserEvents();trace.phase('cycling');
  trace.receive('Runtime.consoleAPICalled',{type:'assert',args:[{value:'bad wheel matrix'}],
    stackTrace:{callFrames:[{functionName:'drawBike',url:'http://127.0.0.1/bike.js',lineNumber:9,columnNumber:3}]}});
  assert.match(trace.errors[0],/bad wheel matrix\n.*drawBike .*bike\.js:10:4/);
});

test('automatic walking covers the same distance at 4 and 60 FPS, turns at corners, and cannot skip a thin obstacle',()=>{
  const points=[[0,0],[4,0],[4,0],[4,8],[20,8]],cum=cumulativeDistances(points);
  const cursor=()=>({points,cum,total:cum.at(-1),dist:0,segment:0,speed:14});
  function walk(hz){
    const route=cursor();let point=points[0];
    for(let i=0;i<hz;i++)point=advanceRouteWalk(route,point,1/hz,(a,b)=>{
      assert(Math.hypot(b[0]-a[0],b[1]-a[1])<.700001);
      assert(a[0]===b[0]||a[1]===b[1],'a step cannot cut across a corner');return true;
    }).point;
    assert(Math.abs(route.dist-14)<1e-6);assert(Math.hypot(point[0]-6,point[1]-8)<1e-6);
  }
  walk(4);walk(60);
  const route=cursor(),r=advanceRouteWalk(route,points[0],60,(_a,b)=>b[1]<1.03);
  assert.equal(r.status,'blocked');assert(r.point[1]<1.03&&route.dist<5.03);
  assert.equal(advanceRouteWalk(cursor(),points[0],60,()=>true).seconds,.5,'a resumed frame must not jump across campus');
});

test('watch reports failure, retries an edit to the same dirty file, and refuses stale results', {timeout:90000},()=>fixture(async(dir,write)=>{
  await mkdir(join(dir,'scripts'));await mkdir(join(dir,'verification'));
  for(const name of ['refactor-guard.mjs','guard-git.mjs'])await copyFile(new URL('../scripts/'+name,import.meta.url),join(dir,'scripts',name));
  // Exercise the real orchestration and Git in a disposable checkout. Tiny
  // stand-ins keep this test independent of a browser and a second full site.
  for(const name of ['guard.test','geometry-check','elysia-check','campus-life-browser'])await write('verification/'+name+'.mjs','');
  await write('scripts/pack-campus.mjs','');
  await write('verification/campus-life-check.mjs',[
    "import {readFileSync,writeFileSync,existsSync} from 'node:fs';",
    "import {setTimeout as wait} from 'node:timers/promises';",
    "const state=readFileSync('input','utf8');",
    "if(state==='broken')throw Error('fixture route blocked');",
    "if(state==='hold'){writeFileSync('.campus-guard/ready','1');while(!existsSync('.campus-guard/resume'))await wait(60);}"
  ].join('\n'));
  await write('input','original');const base=commit(dir,'fixture'),out=join(dir,'.campus-guard');
  await write('input','broken');const listing=status(dir);
  let child,closed,output='';
  function start(verb){
    child=spawn(process.execPath,['scripts/refactor-guard.mjs',verb,'--base',base],{cwd:dir,windowsHide:true,stdio:['ignore','pipe','pipe']});
    child.stdout.on('data',b=>{output+=b;});child.stderr.on('data',b=>{output+=b;});
    closed=new Promise((ok,no)=>{child.once('error',no);child.once('close',ok);});
  }
  async function waitFor(fn){
    const until=Date.now()+32000;
    while(Date.now()<until){if(await fn())return;if(child.exitCode!==null)break;await delay(80);}
    assert.fail('Fixture did not reach expected state: '+output);
  }
  const latest=async()=>JSON.parse(await readFile(join(out,'latest.json'),'utf8'));
  async function getReport(){return JSON.parse(await readFile(join(dir,dirname((await latest()).report),'report.json'),'utf8'));}
  try{
    start('watch');await waitFor(async()=>{try{return (await latest()).outcome==='FAIL';}catch{return false;}});
    const bad=await getReport();assert.equal(bad.base,base);assert.deepEqual(bad.skipped,['webgl','canvas']);
    assert.match(await readFile(join(bad.dir,'campus-life.log'),'utf8'),/fixture route blocked/);
    await write('input','fixed');assert.equal(status(dir),listing);
    await waitFor(async()=>{try{return (await latest()).outcome==='PASS';}catch{return false;}});assert.equal(await closed,0);
    const good=await getReport();assert.equal(good.base,bad.base);assert.notEqual(good.dir,bad.dir);
    assert.match(await readFile(join(good.dir,'changes.patch'),'utf8'),/\+fixed/);
    assert.equal((await readdir(join(out,'runs'))).length,2);
    await write('input','hold');start('check');await waitFor(async()=>{try{await access(join(out,'ready'));return true;}catch{return false;}});
    await write('input','changed during verification');await write('.campus-guard/resume','1');
    await waitFor(async()=>{try{return (await latest()).outcome==='STALE';}catch{return false;}});assert.equal(await closed,1);
    const stale=await getReport();assert.notEqual(stale.tree,stale.endTree);assert(stale.steps.every(s=>s.code===0));
    assert.equal(git(dir,['show',':input']),'original');
  }finally{if(child?.exitCode===null){await write('.campus-guard/resume','1');child.kill();await closed;}}
}));
