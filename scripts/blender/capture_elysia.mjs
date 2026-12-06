// node scripts/blender/capture_elysia.mjs [directory containing Elysia-Viewer.html]
import {readFile,writeFile,mkdtemp,rm,access} from 'node:fs/promises';
import {tmpdir} from 'node:os';import {dirname,join,resolve} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';import {spawn} from 'node:child_process';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
const here=dirname(fileURLToPath(import.meta.url)),dir=resolve(process.argv[2]??join(here,'../../verification/elysia-reference'));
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
  const state=await ev(`(()=>{const s=characterStudy;s.pose(true);const bind=s.handSpan();s.pose(false);return {meshCount:s.meshCount,bones:s.bones,sha256:s.sha256,bind,relaxed:s.handSpan()}})()`);
  assert(state.meshCount>0&&state.bones>0);assert(state.relaxed>0&&state.relaxed<state.bind,'Arms move toward the torso.');
  const source=await readFile(join(dir,'Elysia-Ego.glb')).catch(e=>{if(e.code!=='ENOENT')throw e;return null});
  if(source)assert.equal(state.sha256,createHash('sha256').update(source).digest('hex'),'Viewer must embed the delivered GLB.');
  for(const view of ['front','quarter','back','face']){
    await ev(`(async()=>{document.querySelector('[data-view="${view}"]').click();await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));characterStudy.draw()})()`);
    const shot=await cmd('Page.captureScreenshot',{format:'png',fromSurface:true});
    await writeFile(join(dir,view+'.png'),Buffer.from(shot.data,'base64'));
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
  assert.deepEqual(remote,[],'No external resources may be requested');assert.deepEqual(errors,[]);
  console.log(JSON.stringify(state));
}catch(err){console.error(logs);throw err}finally{
  sock?.close();if(child.exitCode===null){const stopped=new Promise(r=>child.once('exit',r));child.kill();await Promise.race([stopped,delay(1500)])}
  await rm(profile,{recursive:true,force:true,maxRetries:4,retryDelay:250}).catch(()=>{});
}
