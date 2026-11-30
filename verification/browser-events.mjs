import {appendFileSync} from 'node:fs';
// CDP locations are zero based. Preserve uncaught exception stacks as the
// browser reports them; for console.assert/error add their CDP call frames.
function stackOf(trace){
  const lines=[];
  for(let t=trace;t;t=t.parent)for(const f of t.callFrames??[])
    lines.push('    at '+(f.functionName||'<anonymous>')+' ('+f.url+':'+(f.lineNumber+1)+':'+(f.columnNumber+1)+')');
  return lines.join('\n');
}
export function createBrowserEvents(file){
  const errors=[],seen=new Set();let phase='launch',links=0;
  // Bundled offline modules have base64 URLs; keep logs readable and do not
  // write entire module bodies into a stack.
  const short=s=>String(s??'').replace(/data:[^\s(),]*;base64,[A-Za-z0-9+/=]+/g,'<bundled-module>').slice(0,18000);
  function event(kind,message,stack='',fatal=false){
    const e={at:new Date().toISOString(),phase,kind,message:short(message),stack:short(stack),fatal};
    if(file)appendFileSync(file,JSON.stringify(e)+'\n');
    if(fatal&&!seen.has(e.message)){seen.add(e.message);errors.push(e.message+(e.stack?'\n'+e.stack:''));}
  }
  return {errors,event,phase(p){phase=p;event('phase',p);},get links(){return links;},
    receive(method,p){
      if(method==='Runtime.exceptionThrown'){
        const d=p.exceptionDetails,s=d.exception?.description??'';
        event('exception',s.split('\n')[0]||d.text,s||stackOf(d.stackTrace),true);
      }else if(method==='Runtime.consoleAPICalled'){
        const msg=p.args.map(a=>a.description??a.value??a.type).join(' ');
        const fatal=['error','assert'].includes(p.type)||/Campus model failed|Shader Error|VALIDATE_STATUS:\s*false/i.test(msg);
        if(fatal||p.type==='warning')event('console.'+p.type,msg,stackOf(p.stackTrace),fatal);
      }else if(method==='Runtime.bindingCalled'&&p.name==='__campusProbe'){
        const e=JSON.parse(p.payload);
        if(e.kind==='link'&&e.ok){links++;return;}
        event(e.kind,e.message,e.stack,true);
      }else if(method==='Inspector.targetCrashed')event('crash','Browser target crashed','',true);
    }};
}
// Only injected by CDP in a new disposable profile.
export const browserProbe=`(() => {
  const send=e=>globalThis.__campusProbe(JSON.stringify(e));
  addEventListener('unhandledrejection',e=>send({kind:'rejection',message:String(e.reason),stack:e.reason?.stack}));
  const gl=globalThis.WebGL2RenderingContext?.prototype;if(!gl)return;
  const link=gl.linkProgram;
  gl.linkProgram=function(program){link.call(this,program);const ok=this.getProgramParameter(program,this.LINK_STATUS);
    send({kind:'link',ok,message:ok?'':(this.getProgramInfoLog(program)||'WebGL program failed to link'),stack:ok?'':new Error().stack});};
})();`;
