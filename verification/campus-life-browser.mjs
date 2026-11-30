// Exercise the actual map, input handlers and both render paths on localhost.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {access,mkdtemp,readFile,writeFile,rm,mkdir} from 'node:fs/promises';
import {join,resolve,sep} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {serve} from '../server.mjs';

const mode=process.argv[2]??'webgl';assert(['webgl','canvas'].includes(mode));
const offline=process.argv[3]?pathToFileURL(resolve(process.argv[3])).href:null;
const dir=fileURLToPath(new URL('./references/campus-life/',import.meta.url));
await mkdir(dir,{recursive:true});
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
const delay=ms=>new Promise(ok=>setTimeout(ok,ms)),pending=new Map(),errors=[];
async function until(fn,label,ms=75000){const end=Date.now()+ms;while(Date.now()<end){if(errors.length)throw Error(errors.join('\n'));if(await fn())return;await delay(120);}throw Error('Timed out: '+label+' '+log);}
async function connect(url){const ws=new WebSocket(url);await new Promise((ok,no)=>{ws.onopen=ok;ws.onerror=no;});return ws;}
function c(method,params={}){return new Promise((ok,no)=>{const id=++seq;pending.set(id,{ok,no,t:setTimeout(()=>{pending.delete(id);no(Error('CDP timeout '+method));},75000)});tab.send(JSON.stringify({id,method,params}));});}
async function ev(expression){const r=await c('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description??r.exceptionDetails.text);return r.result.value;}
const click=id=>ev('document.querySelector('+JSON.stringify(id)+').click()');
const state=k=>ev('document.querySelector("#stage")?.dataset['+JSON.stringify(k)+']');
const press=(type,key,code)=>c('Input.dispatchKeyEvent',{type,key,code,windowsVirtualKeyCode:key===' '?32:key.toUpperCase().charCodeAt(0)});
const snap=async name=>{const {data}=await c('Page.captureScreenshot',{format:'webp',quality:83,captureBeyondViewport:false});await writeFile(join(dir,mode+'-'+name+'.webp'),Buffer.from(data,'base64'));};
try {
  let port;await until(async()=>{try{port=(await readFile(join(profile,'DevToolsActivePort'),'utf8')).split(/\r?\n/)[0];return port;}catch{return false;}},'local browser',18000);
  const endpoint='http://127.0.0.1:'+port;
  console.log('Connecting to browser');
  browserSocket=await connect((await(await fetch(endpoint+'/json/version',{signal:AbortSignal.timeout(10000)})).json()).webSocketDebuggerUrl);
  tab=await connect((await(await fetch(endpoint+'/json/new?about:blank',{method:'PUT',signal:AbortSignal.timeout(10000)})).json()).webSocketDebuggerUrl);
  tab.onmessage=({data})=>{const m=JSON.parse(data),p=pending.get(m.id);if(p){pending.delete(m.id);clearTimeout(p.t);m.error?p.no(Error(JSON.stringify(m.error))):p.ok(m.result);}
    if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.exception?.description??m.params.exceptionDetails.text);
    if(m.method==='Runtime.consoleAPICalled'){const msg=m.params.args.map(a=>a.value??a.description).join(' ');if(/Campus model failed|Shader Error|Uncaught/i.test(msg))errors.push(msg);}
    if(m.method==='Fetch.requestPaused'){const {requestId,request}=m.params;
      const op=request.url.startsWith(base)?c('Fetch.continueRequest',{requestId}):c('Fetch.failRequest',{requestId,errorReason:'Aborted'});
      op.catch(e=>errors.push(e.message));}
  };
  await c('Page.enable');await c('Runtime.enable');await c('Fetch.enable',{patterns:[{urlPattern:'http://*'},{urlPattern:'https://*'}]});
  await c('Page.bringToFront');await c('Emulation.setDeviceMetricsOverride',{width:1140,height:750,deviceScaleFactor:.85,mobile:false});
  await c('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
  if(mode==='canvas')await c('Page.addScriptToEvaluateOnNewDocument',{source:"const ctx=HTMLCanvasElement.prototype.getContext;HTMLCanvasElement.prototype.getContext=function(n,...a){return n==='webgl2'?null:ctx.call(this,n,...a);}"});
  console.log('Loading',mode,offline?'from file':'over HTTP');await c('Page.navigate',{url:offline??(base+'?route=class12')});
  await until(async()=>(await state('ready'))==='true','model ready');
  assert.equal(await state('renderer'),mode);
  if(offline)await click('#class-trip'); // The same entry point as double-clicking the file.
  await until(async()=>Number(await state('guide'))>0,'visible guidance');
  assert.equal(await ev('document.querySelector("#route-from").value'),'b-712688860');
  assert.equal(await ev('document.querySelector("#route-to").value'),'teaching');
  console.log('PASS',mode,'route:',await ev('document.querySelector("#route-summary").textContent'));
  await snap('route');await click('#route-walk');
  await until(async()=>await ev('!document.querySelector("#route-nav").hidden')&&Number(await state('guide'))<=7,'walking route');
  await snap('navigation');
  await click('#route-clear');await click('#lighting');await click('[data-light="sunset"]');
  await until(async()=>await state('lifePeriod')==='sunset','evening');
  assert.equal(await state('people'),'42');assert.equal(await state('buses'),'2');
  await click('#life-visit');await until(()=>ev('document.querySelector("#env-panel").hidden'),'track viewpoint');
  await snap('track');
  await click('#lighting');await click('#bus-visit');await until(()=>ev('document.querySelector("#env-panel").hidden'),'bus viewpoint');await snap('bus');
  await click('#lighting');await click('[data-light="night"]');
  await until(async()=>await state('lifePeriod')==='night'&&await ev('document.querySelector(".viewport").dataset.lighting==="night"'),'night lighting');
  await click('#campus-life');await until(async()=>await state('people')==='0','crowd off');await click('#campus-life');
  await click('[data-light="noon"]');await click('#bridge-ride');
  await until(async()=>await state('riding')==='true','on bicycle at the bridge');
  await ev('document.querySelector("#stage").focus()');await press('keyDown','w','KeyW');
  await until(async()=>Number(await state('bikeSpeed'))>=10,'cycling acceleration',50000);
  console.log('PASS',mode,'cycling:',await ev('document.querySelector("#bike-info").textContent'));
  await press('keyUp','w','KeyW');await snap('bridge');
  await press('keyDown',' ','Space');await until(async()=>Number(await state('bikeSpeed'))===0,'braking',40000);await press('keyUp',' ','Space');
  assert.equal(Number(await state('jumpY')),0);
  await c('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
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
  assert.deepEqual(errors,[]);console.log('PASS',mode,'walk, schedule, actors, night lighting, bridge, brake, mobile controls and dismount');
} catch(e){console.error(e);throw e;} finally {
  for(const p of pending.values())clearTimeout(p.t);
  tab?.close();if(browserSocket?.readyState===1){browserSocket.send(JSON.stringify({id:1,method:'Browser.close'}));await delay(450);browserSocket.close();}
  if(browser.exitCode===null)browser.kill();
  server.close();server.closeAllConnections();
  if(resolve(profile).startsWith(tmp+sep+'campus-life-browser-'))await rm(profile,{recursive:true,force:true,maxRetries:2,retryDelay:150}).catch(()=>{});
}
