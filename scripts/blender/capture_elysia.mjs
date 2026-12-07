// node scripts/blender/capture_elysia.mjs [directory containing Elysia-Viewer.html]
import {readFile,writeFile,mkdtemp,rm,access} from 'node:fs/promises';
import {tmpdir} from 'node:os';import {dirname,join,resolve} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';import {spawn,spawnSync} from 'node:child_process';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
const here=dirname(fileURLToPath(import.meta.url)),dir=resolve(process.argv.slice(2).find(a=>!a.startsWith('--'))??join(here,'../../verification/elysia-reference'));
const urls=pathToFileURL(join(dir,'Elysia-Viewer.html'));urls.searchParams.set('plate','1');
const delay=ms=>new Promise(r=>setTimeout(r,ms));
const browserPaths=[process.env.CHROME_PATH,'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe','C:/Program Files/Google/Chrome/Application/chrome.exe','/usr/bin/chromium'].filter(Boolean);
let bin;for(const p of browserPaths){try{await access(p);bin=p;break}catch{}}
if(!bin)throw Error('Set CHROME_PATH to a Chromium browser executable.');
const profile=await mkdtemp(join(tmpdir(),'elysia-webgl-'));
const child=spawn(bin,['--headless=new','--no-first-run','--no-default-browser-check','--disable-extensions','--disable-background-networking','--disable-renderer-backgrounding','--disable-background-timer-throttling','--disable-backgrounding-occluded-windows','--remote-debugging-port=0','--use-angle=swiftshader','--enable-unsafe-swiftshader','--user-data-dir='+profile,'about:blank'],{stdio:['ignore','ignore','pipe'],windowsHide:true});
let logs='';child.stderr.on('data',chunk=>logs=(logs+chunk).slice(-1600));
let sock;
try{
  let port;for(let i=0;i<150&&!port;i++){try{port=(await readFile(join(profile,'DevToolsActivePort'),'utf8')).split(/\r?\n/)[0]}catch{if(child.exitCode!=null)throw Error('Browser could not launch: '+child.exitCode);await delay(100)}}
  if(!port)throw Error('Browser did not open a debugging port');
  const tab=await(await fetch('http://127.0.0.1:'+port+'/json/new?about:blank',{method:'PUT'})).json();
  sock=new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((ok,no)=>{sock.onopen=ok;sock.onerror=no});
  let id=0;const pending=new Map(),errors=[],remote=[];
  sock.onmessage=({data})=>{const m=JSON.parse(data),p=pending.get(m.id);
    if(p){pending.delete(m.id);clearTimeout(p.timer);m.error?p.no(Error(m.error.message)):p.ok(m.result)}
    if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.exception?.description??m.params.exceptionDetails.text);
    if(m.method==='Runtime.consoleAPICalled'&&m.params.type==='error')errors.push(m.params.args.map(a=>a.value??a.description).join(' '));
    if(m.method==='Network.requestWillBeSent'&&/^https?:/.test(m.params.request.url))remote.push(m.params.request.url)
  };
  function cmd(method,params={}){return new Promise((ok,no)=>{const n=++id;const timer=setTimeout(()=>{pending.delete(n);no(Error('Timed out '+method))},25000);pending.set(n,{ok,no,timer});sock.send(JSON.stringify({id:n,method,params}))})}
  async function ev(expression){const m=await cmd('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(m.exceptionDetails)throw Error(m.exceptionDetails.exception?.description??m.exceptionDetails.text);return m.result.value}
  for(const domain of ['Page','Runtime','Network'])await cmd(domain+'.enable');
  await cmd('Emulation.setDeviceMetricsOverride',{width:820,height:1080,deviceScaleFactor:1,mobile:false});
  await cmd('Page.navigate',{url:urls.href});
  let ready;for(let i=0;i<150&&!ready;i++){if(errors.length)throw Error(errors.join('\n'));ready=await ev('!!window.characterStudy');if(!ready)await delay(160)}
  if(!ready)throw Error('No embedded GLB loaded: '+await ev('document.body.innerText.slice(-250)'));
  const {meshCount,bones,sha256,duration,opening,bind,pose,inhale,loop}=await ev(`(()=>{const s=characterStudy;s.pose(true);const bind=s.joints();s.pose(false);const pose=s.joints();s.seek(1.25);const inhale=s.joints();s.seek(s.duration);const loop=s.joints();s.pose(false);return {meshCount:s.meshCount,bones:s.bones,sha256:s.sha256,duration:s.duration,opening:s.opening,bind,pose,inhale,loop}})()`);
  const delta=(a,b)=>Math.hypot(...a.map((v,i)=>v-b[i]));
  const bend=(a,b,c)=>{const u=b.map((v,i)=>v-a[i]),v=c.map((x,i)=>x-b[i]);return Math.acos(Math.max(-1,Math.min(1,u.reduce((s,x,i)=>s+x*v[i],0)/(Math.hypot(...u)*Math.hypot(...v)))))*180/Math.PI};
  const state={meshCount,bones,sha256,duration,gestureElbow:bend(pose.right_upper_arm,pose.right_lower_arm,pose.right_hand),supportKnee:bend(pose.left_upper_leg,pose.left_lower_leg,pose.left_foot),freeKnee:bend(pose.right_upper_leg,pose.right_lower_leg,pose.right_foot),handHeightDifference:pose.right_hand[1]-pose.left_hand[1]};
  assert.equal(bones,92);assert(meshCount>0&&Math.abs(duration-5)<1e-5);
  assert(state.gestureElbow>47&&state.gestureElbow<125&&state.handHeightDifference>.18,'The offered hand is distinctly raised and the elbow bent.');
  assert(state.freeKnee>state.supportKnee+10&&state.supportKnee>2,'Weight-bearing and free legs should read differently.');
  assert(Math.abs(bind.right_hand[1]-bind.left_hand[1])<1e-4&&delta(bind.right_hand,pose.right_hand)>.18,'Neutral pose is recoverable.');
  for(const n of Object.keys(pose)){assert(delta(pose[n],opening[n])<.00015,'Default GLB matches the first animated frame: '+n);assert(delta(pose[n],loop[n])<.00015,'Loop closes: '+n)}
  assert(delta(inhale.right_hand,pose.right_hand)>.003&&delta(inhale.left_foot,pose.left_foot)<.0002&&delta(inhale.right_foot,pose.right_foot)<.0002,'Gesture breathes, feet remain planted.');
  const source=await readFile(join(dir,'Elysia-Ego.glb')).catch(e=>{if(e.code!=='ENOENT')throw e;return null});
  if(source)assert.equal(state.sha256,createHash('sha256').update(source).digest('hex'),'Viewer must embed the delivered GLB.');
  for(const view of ['front','quarter','back','face']){
    await ev(`(async()=>{document.querySelector('[data-view="${view}"]').click();await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));characterStudy.draw()})()`);
    const shot=await cmd('Page.captureScreenshot',{format:'png',fromSurface:true});
    await writeFile(join(dir,view+'.png'),Buffer.from(shot.data,'base64'));
  }
  if(process.argv.includes('--motion')){
    const frameDir=await mkdtemp(join(profile,'frames-')),fps=15,count=Math.round(duration*fps);
    await cmd('Emulation.setDeviceMetricsOverride',{width:500,height:660,deviceScaleFactor:1,mobile:false});
    await ev("characterStudy.setView('quarter')");
    for(let i=0;i<count;i++){
      await ev(`(async()=>{characterStudy.seek(${i/fps});await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))})()`);
      const pic=await cmd('Page.captureScreenshot',{format:'png',fromSurface:true});
      await writeFile(join(frameDir,String(i).padStart(3,'0')+'.png'),Buffer.from(pic.data,'base64'));
    }
    const enc=spawnSync('python',[join(here,'encode_elysia_motion.py'),frameDir,join(dir,'Elysia-Idle.gif'),String(fps)],{windowsHide:true,encoding:'utf8'});
    if(enc.status!==0)throw Error(enc.stderr||enc.error?.message||'GIF encoding failed.');
    console.log(enc.stdout.trim());
  }
  await cmd('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await ev("document.body.classList.remove('plate');document.querySelector('[data-view=front]').click()");
  const fits=await ev('document.documentElement.scrollWidth<=innerWidth && document.querySelector("nav").getBoundingClientRect().bottom<=innerHeight');assert(fits,'Mobile controls fit the viewport.');
  await cmd('Emulation.setDeviceMetricsOverride',{width:1500,height:814,deviceScaleFactor:1,mobile:false});
  const cards=[['front','正面','01'],['back','背面','02'],['face','面部','03']];
  const sheet=`<style>*{box-sizing:border-box}body{margin:0;background:#f5f1f4;color:#4d3d50;padding:20px 24px;display:flex;flex-direction:column;font:16px "Microsoft YaHei","Segoe UI",sans-serif;gap:14px;height:100vh}header{display:flex;align-items:baseline;justify-content:space-between;padding:0;border:none;height:48px}h1{margin:0;font:500 28px "SimSun",serif;letter-spacing:.08em}header span{font-size:14px;margin-left:14px}header small{display:inline;font:10px "Segoe UI",sans-serif;letter-spacing:.22em}section{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;min-height:0;flex:1}figure{margin:0;min-height:0;display:grid;grid-template-rows:minmax(0,1fr) 27px;gap:6px}img{display:block;width:100%;height:100%;object-fit:cover;border-radius:2px}figcaption{padding:2px 4px;font-size:14px}i{font:11px 'Segoe UI',sans-serif;color:#7a627b;letter-spacing:.1em;margin-right:10px}</style><header><h1>爱莉希雅<span>真我·人之律者</span></h1><small>ELYSIA &nbsp; / &nbsp; CHARACTER STUDY</small></header><section>${cards.map(([v,label,num])=>'<figure><img src="'+v+'.png"><figcaption><i>'+num+'</i>'+label+'</figcaption></figure>').join('')}</section>`;
  await ev(`(async()=>{document.body.className='';document.body.innerHTML=${JSON.stringify(sheet)};await Promise.all([...document.images].map(i=>i.decode()));await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))})()`);
  const cover=await cmd('Page.captureScreenshot',{format:'jpeg',quality:92,fromSurface:true});
  await writeFile(join(dir,'Elysia-Views.jpg'),Buffer.from(cover.data,'base64'));
  if(process.env.ELYSIA_BEFORE_FRONT){
    const old=(await readFile(process.env.ELYSIA_BEFORE_FRONT)).toString('base64');
    await cmd('Emulation.setDeviceMetricsOverride',{width:1080,height:784,deviceScaleFactor:1,mobile:false});
    const compare=sheet.slice(0,sheet.indexOf('</style>'))+'section{grid-template-columns:1fr 1fr}img{object-fit:contain;background:#c8c0ce}header{height:42px}</style><header><h1>爱莉希雅<span>站姿对照</span></h1><small>POSE STUDY</small></header><section><figure><img src="data:image/png;base64,'+old+'"><figcaption><i>01</i>原站姿</figcaption></figure><figure><img src="front.png"><figcaption><i>02</i>伸手相邀</figcaption></figure></section>';
    await ev(`(async()=>{document.body.innerHTML=${JSON.stringify(compare)};await Promise.all([...document.images].map(i=>i.decode()));await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))})()`);
    const pic=await cmd('Page.captureScreenshot',{format:'jpeg',quality:93,fromSurface:true});
    await writeFile(join(dir,'Elysia-Pose-Compare.jpg'),Buffer.from(pic.data,'base64'));
  }
  assert.deepEqual(remote,[],'No external resources may be requested');assert.deepEqual(errors,[]);
  console.log(JSON.stringify(state));
}catch(err){console.error(logs);throw err}finally{
  sock?.close();if(child.exitCode===null){const stopped=new Promise(r=>child.once('exit',r));child.kill();await Promise.race([stopped,delay(1500)])}
  await rm(profile,{recursive:true,force:true,maxRetries:4,retryDelay:250}).catch(()=>{});
}
