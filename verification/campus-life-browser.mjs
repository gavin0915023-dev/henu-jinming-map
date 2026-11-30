// Exercise the actual map, input handlers and both render paths on localhost.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {access,mkdtemp,readFile,writeFile,rm,mkdir} from 'node:fs/promises';
import {join,resolve,sep} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {serve} from '../server.mjs';
import {createBrowserEvents,browserProbe} from './browser-events.mjs';

const mode=process.argv[2]??'webgl';assert(['webgl','canvas'].includes(mode));
const offline=process.argv[3]?pathToFileURL(resolve(process.argv[3])).href:null;
const guarded=process.env.CAMPUS_ASSERT_FRAMES==='1',fault=process.env.CAMPUS_GUARD_FAULT||null;
assert(!fault||(guarded&&!offline&&['matrix','bounds'].includes(fault)),'Faults require a disposable local HTTP guard run.');
const dir=process.env.CAMPUS_GUARD_DIR?resolve(process.env.CAMPUS_GUARD_DIR):fileURLToPath(new URL('./references/campus-life/',import.meta.url));
await mkdir(dir,{recursive:true});
const trace=createBrowserEvents(process.env.CAMPUS_GUARD_DIR?join(dir,'events.jsonl'):null);
const browserPaths=[process.env.CHROME_PATH,'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe','C:/Program Files/Google/Chrome/Application/chrome.exe','/usr/bin/chromium','/usr/bin/google-chrome'].filter(Boolean);
let exe;for(const p of browserPaths){try{await access(p);exe=p;break;}catch{}}
assert(exe,'Set CHROME_PATH to the local browser executable.');
const server=serve(0);await new Promise(ok=>server.once('listening',ok));
const base='http://127.0.0.1:'+server.address().port+'/';
const tmp=resolve(dir),profile=await mkdtemp(join(tmp,'campus-life-browser-'));
console.log('Starting local',mode,'browser');
const browser=spawn(exe,['--headless=new','--no-first-run','--no-default-browser-check','--no-proxy-server','--disable-extensions','--disable-background-networking','--disable-crash-reporter','--enable-logging=stderr','--use-angle=swiftshader','--enable-unsafe-swiftshader','--disable-renderer-backgrounding','--disable-background-timer-throttling','--disable-backgrounding-occluded-windows','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{windowsHide:true,stdio:['ignore','ignore','pipe']});
let log='',tab,browserSocket,seq=0;
browser.stderr.on('data',s=>{log=(log+s).slice(-2200);});browser.on('error',e=>{log+=e.message;});
const delay=ms=>new Promise(ok=>setTimeout(ok,ms)),pending=new Map(),errors=trace.errors,checked=new Set();
async function until(fn,label,ms=75000){const end=Date.now()+ms;while(Date.now()<end){if(errors.length)throw Error(errors.join('\n'));if(await fn())return;await delay(120);}throw Error('Timed out: '+label+' '+log);}
async function connect(url){const ws=new WebSocket(url);await new Promise((ok,no)=>{ws.onopen=ok;ws.onerror=no;});return ws;}
function c(method,params={}){return new Promise((ok,no)=>{const id=++seq;pending.set(id,{ok,no,t:setTimeout(()=>{pending.delete(id);no(Error('CDP timeout '+method));},75000)});tab.send(JSON.stringify({id,method,params}));});}
async function ev(expression){const r=await c('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description??r.exceptionDetails.text);return r.result.value;}
const click=id=>ev('document.querySelector('+JSON.stringify(id)+').click()');
const state=k=>ev('document.querySelector("#stage")?.dataset['+JSON.stringify(k)+']');
async function checkedMode(modeName){
  if(!guarded)return;
  let sample;await until(async()=>{sample=JSON.parse((await state('checkedFrame'))||'null');return sample?.mode===modeName;},'rendered '+modeName);
  assert(sample.frame>0&&sample.objects>0&&sample.renderer===mode);checked.add(modeName);trace.event('frame',JSON.stringify(sample));
}
const press=(type,key,code)=>c('Input.dispatchKeyEvent',{type,key,code,windowsVirtualKeyCode:key===' '?32:key.toUpperCase().charCodeAt(0)});
const snap=async name=>{const {data}=await c('Page.captureScreenshot',{format:'webp',quality:83,captureBeyondViewport:false});await writeFile(join(dir,mode+'-'+name+'.webp'),Buffer.from(data,'base64'));};
try {
  let port;await until(async()=>{try{port=(await readFile(join(profile,'DevToolsActivePort'),'utf8')).split(/\r?\n/)[0];return port;}catch{return false;}},'local browser',18000);
  const endpoint='http://127.0.0.1:'+port;
  console.log('Connecting to browser');
  browserSocket=await connect((await(await fetch(endpoint+'/json/version',{signal:AbortSignal.timeout(10000)})).json()).webSocketDebuggerUrl);
  tab=await connect((await(await fetch(endpoint+'/json/new?about:blank',{method:'PUT',signal:AbortSignal.timeout(10000)})).json()).webSocketDebuggerUrl);
  tab.onmessage=({data})=>{const m=JSON.parse(data),p=pending.get(m.id);if(p){pending.delete(m.id);clearTimeout(p.t);m.error?p.no(Error(JSON.stringify(m.error))):p.ok(m.result);}
    if(m.method)trace.receive(m.method,m.params);
    if(m.method==='Network.responseReceived'){
      const r=m.params.response;if(r.url.startsWith(base)&&r.status>=400)trace.event('http',r.status+' '+new URL(r.url).pathname,'',true);
    }
    if(m.method==='Fetch.requestPaused'){const {requestId,request}=m.params;
      const op=request.url.startsWith(base)?c('Fetch.continueRequest',{requestId}):c('Fetch.failRequest',{requestId,errorReason:'Aborted'});
      op.catch(e=>errors.push(e.message));}
  };
  await c('Page.enable');await c('Runtime.enable');await c('Network.enable');
  await c('Runtime.addBinding',{name:'__campusProbe'});await c('Page.addScriptToEvaluateOnNewDocument',{source:browserProbe});
  await c('Fetch.enable',{patterns:[{urlPattern:'http://*'},{urlPattern:'https://*'}]});
  await c('Page.bringToFront');await c('Emulation.setDeviceMetricsOverride',{width:1140,height:750,deviceScaleFactor:.85,mobile:false});
  await c('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
  if(mode==='canvas')await c('Page.addScriptToEvaluateOnNewDocument',{source:"const ctx=HTMLCanvasElement.prototype.getContext;HTMLCanvasElement.prototype.getContext=function(n,...a){return n==='webgl2'?null:ctx.call(this,n,...a);}"});
  const start=new URL(offline??base);if(!offline)start.searchParams.set('route','class12');if(guarded)start.searchParams.set('assertFrames','1');
  trace.phase('startup');console.log('Loading',mode,offline?'from file':'over HTTP');await c('Page.navigate',{url:start.href});
  await until(async()=>(await state('ready'))==='true','model ready');
  assert.equal(await state('renderer'),mode);
  await checkedMode('orbit');
  if(fault){
    trace.phase('deliberate '+fault);
    // Change only this tab's actual Three.js camera. No mutation API or
    // fault query parameter is shipped with the application.
    await ev(`(async()=>{const T=await import('three'),p=T.PerspectiveCamera.prototype,original=p.updateMatrixWorld;
      p.updateMatrixWorld=function(...args){${fault==='bounds'?'this.position.x=1e8;':''}original.apply(this,args);${fault==='matrix'?'this.projectionMatrix.elements[0]=NaN;':''}};})()`);
    // Force a real render, including on a stationary/reduced-motion display.
    await click('#zoom-in');await until(()=>false,'expected '+fault+' assertion',12000);
  }
  if(offline)await click('#class-trip'); // The same entry point as double-clicking the file.
  await until(async()=>Number(await state('guide'))>0,'visible guidance');
  assert.equal(await ev('document.querySelector("#route-from").value'),'b-712688860');
  assert.equal(await ev('document.querySelector("#route-to").value'),'teaching');
  console.log('PASS',mode,'route:',await ev('document.querySelector("#route-summary").textContent'));
  await snap('route');trace.phase('walking route');await click('#route-walk');
  await until(async()=>await ev('!document.querySelector("#route-nav").hidden')&&Number(await state('guide'))<=7,'walking route');
  await snap('navigation');
  await checkedMode('fps');
  if(guarded){trace.phase('third person');await click('#walk-cam');await checkedMode('third');await click('#walk-cam');await checkedMode('fps');}
  trace.phase('campus life');
  await click('#route-clear');await click('#lighting');await click('[data-light="sunset"]');
  await until(async()=>await state('lifePeriod')==='sunset','evening');
  assert.equal(await state('people'),'42');assert.equal(await state('buses'),'2');
  await click('#life-visit');await until(()=>ev('document.querySelector("#env-panel").hidden'),'track viewpoint');
  await snap('track');
  await click('#lighting');await click('#bus-visit');await until(()=>ev('document.querySelector("#env-panel").hidden'),'bus viewpoint');await snap('bus');
  await click('#lighting');await click('[data-light="night"]');
  await until(async()=>await state('lifePeriod')==='night'&&await ev('document.querySelector(".viewport").dataset.lighting==="night"'),'night lighting');
  await click('#campus-life');await until(async()=>await state('people')==='0','crowd off');await click('#campus-life');
  trace.phase('cycling');await click('[data-light="noon"]');await click('#bridge-ride');
  await until(async()=>await state('riding')==='true','on bicycle at the bridge');
  await checkedMode('bike');
  await ev('document.querySelector("#stage").focus()');await press('keyDown','w','KeyW');
  await until(async()=>Number(await state('bikeSpeed'))>=10,'cycling acceleration',50000);
  console.log('PASS',mode,'cycling:',await ev('document.querySelector("#bike-info").textContent'));
  await press('keyUp','w','KeyW');await snap('bridge');
  await press('keyDown',' ','Space');await until(async()=>Number(await state('bikeSpeed'))===0,'braking',40000);await press('keyUp',' ','Space');
  assert.equal(Number(await state('jumpY')),0);
  trace.phase('mobile input');await c('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await c('Emulation.setTouchEmulationEnabled',{enabled:true,maxTouchPoints:2});
  if(!await ev('document.querySelector(".sidebar").classList.contains("collapsed")'))await click('#sheet-toggle');
  await until(()=>ev('document.querySelector("#walk-forward").getBoundingClientRect().width>20'),'mobile controls');
  assert(await ev('["#walk-forward","#walk-back","#walk-bike"].every(s=>{const e=document.querySelector(s),r=e.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth+1&&r.top>=0&&r.bottom<=innerHeight+1;})'));
  const hold=async(id,predicate,label)=>{
    const p=await ev('(()=>{const e=document.querySelector('+JSON.stringify(id)+'),r=e.getBoundingClientRect();const x=r.x+r.width/2,y=r.y+r.height/2;return {x,y,hit:e.contains(document.elementFromPoint(x,y))};})()');assert(p.hit,label+' must be tappable');
    await c('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:p.x,y:p.y}]});
    try{await until(predicate,label,35000);}finally{await c('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});}
  };
  await hold('#walk-forward',async()=>Number(await state('bikeSpeed'))>=4,'touch pedal');
  await hold('#walk-back',async()=>Number(await state('bikeSpeed'))===0,'touch brake');
  await snap('mobile');await press('keyDown','b','KeyB');await press('keyUp','b','KeyB');
  await until(async()=>await state('riding')==='false','dismount');
  if(offline){await click('#share');assert.equal(await ev('location.protocol'),'file:');}
  if(guarded){
    await checkedMode('fps');await click('[data-mode="model"]');await checkedMode('orbit');
    assert.equal(checked.size,4);if(mode==='webgl')assert(trace.links>0,'The driver must actually link WebGL programs.');
    trace.phase('mobile directory on walk exit');
    const sheets=await ev(`(()=>{
      const toggle=document.querySelector('#sheet-toggle'),collapsed=()=>toggle.getAttribute('aria-expanded')==='false';
      const go=mode=>document.querySelector('[data-mode="'+mode+'"]').click();
      if(collapsed())toggle.click();
      go('walk');const automatic=collapsed();go('model');const restored=!collapsed();
      toggle.click();go('walk');go('model');const keptClosed=collapsed();
      go('walk');toggle.click();go('model');return {automatic,restored,keptClosed,keptChoice:!collapsed()};
    })()`);
    assert.deepEqual(sheets,{automatic:true,restored:true,keptClosed:true,keptChoice:true});
    trace.event('pass','checked modes: '+[...checked].join(', ')+'; WebGL programs linked: '+trace.links);
  }
  assert.deepEqual(errors,[]);console.log('PASS',mode,'walk, schedule, actors, night lighting, bridge, brake, mobile controls and dismount');
} catch(e){trace.event('runner',e.message,e.stack,true);throw e;} finally {
  for(const p of pending.values())clearTimeout(p.t);
  tab?.close();if(browserSocket?.readyState===1){browserSocket.send(JSON.stringify({id:1,method:'Browser.close'}));await delay(450);browserSocket.close();}
  if(browser.exitCode===null)browser.kill();
  server.close();server.closeAllConnections();
  if(resolve(profile).startsWith(tmp+sep+'campus-life-browser-'))await rm(profile,{recursive:true,force:true,maxRetries:2,retryDelay:150}).catch(()=>{});
}
