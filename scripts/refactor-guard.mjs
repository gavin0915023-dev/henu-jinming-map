import {spawn} from 'node:child_process';
import {createWriteStream} from 'node:fs';
import {mkdir,mkdtemp,writeFile,rename,readFile} from 'node:fs/promises';
import {finished} from 'node:stream/promises';
import {resolve,join,relative} from 'node:path';
import {fileURLToPath} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';
import {git,head,status,checkpoint,baseline,workingTree} from './guard-git.mjs';

export const root=fileURLToPath(new URL('../',import.meta.url)),out=resolve(root,'.campus-guard');
const node=process.execPath;
function runStep(dir,name,args,env={}){
  const started=Date.now(),log=name+'.log',stream=createWriteStream(join(dir,log)),tail=[];
  console.log('→ '+name);
  return new Promise((ok,no)=>{
    const child=spawn(node,args,{cwd:root,env:{...process.env,...env},stdio:['ignore','pipe','pipe'],windowsHide:true});
    stream.on('error',no);
    let last='';
    function append(data){stream.write(data);last=(last+data.toString()).slice(-6000);}
    child.stdout.on('data',append);child.stderr.on('data',append);
    child.once('error',e=>append(Buffer.from(e.stack+'\n')));
    child.once('close',async(code,signal)=>{
      try{
        stream.end();await finished(stream);
        if(code!==0){tail.push(last.trim());console.error(last.trim().slice(-2800));}
        console.log((code===0?'PASS ':'FAIL ')+name+' · '+((Date.now()-started)/1000).toFixed(1)+'s');
        ok({name,code,signal,log,ms:Date.now()-started,...(tail.length?{error:tail[0]}:{})});
      }catch(e){no(e);}
    });
  });
}
async function attempt(base,{full=false,fault=null,proofs=[]}={}){
  await mkdir(join(out,'runs'),{recursive:true});
  const dir=await mkdtemp(join(out,'runs',new Date().toISOString().replace(/[:.]/g,'-')+'-'));
  const before=head(root),tree=workingTree(root,dir),steps=[],guardEnv=(mode)=>({
    CAMPUS_ASSERT_FRAMES:'1',CAMPUS_GUARD_FAULT:fault??'',CAMPUS_GUARD_DIR:join(dir,mode)
  });
  const suite=fault?[['probe-'+fault,['verification/campus-life-browser.mjs','webgl'],guardEnv('webgl')]]:[
    ['build',['scripts/pack-campus.mjs',join(dir,'campus.html')]],
    ['invariants',['--test','verification/guard.test.mjs']],
    ['geometry',['verification/geometry-check.mjs']],['avatar',['verification/elysia-check.mjs']],
    ['campus-life',['verification/campus-life-check.mjs']],
    ['webgl',['verification/campus-life-browser.mjs','webgl'],guardEnv('webgl')],
    ['canvas',['verification/campus-life-browser.mjs','canvas'],guardEnv('canvas')],
    ...(full?[
      ['offline-html',['verification/campus-life-browser.mjs','canvas',join(dir,'campus.html')],guardEnv('offline')],
      ['legacy-ui',['verification/verify.mjs'],{CAMPUS_VERIFY_OUTPUT:join(dir,'legacy'),CAMPUS_GUARD_UI:'1',CAMPUS_VERIFY_CASE:'',TREE_STUDY:'',CHECK_SATELLITE:'',
        // The original checks still visit every viewpoint; keep representative
        // screenshots in each guard run rather than duplicating the whole gallery.
        CAPTURE_VIEWS:process.env.CAPTURE_VIEWS??'overview,route,walk-third,mobile-walk,mobile-collapsed,fallback'}]
    ]:[])
  ];
  console.log('基线 '+base.slice(0,12)+'；本轮证据：'+dir);
  for(const [name,args,env] of suite){
    const result=await runStep(dir,name,args,env);steps.push(result);
    if(result.code!==0)break;
  }
  const after=head(root),endTree=workingTree(root,dir);
  const outcome=tree!==endTree||before!==after||proofs.some(p=>p.tree!==tree)?'STALE':steps.some(s=>s.code!==0)?'FAIL':'PASS';
  const diffArgs=['--no-color','--no-ext-diff','--no-textconv',base,endTree,'--'];
  const stat=git(root,['diff','--stat',...diffArgs]).trimEnd();
  const patch=git(root,['diff','--binary','--full-index',...diffArgs],{raw:true});
  const failed=steps.find(s=>s.code!==0),change=status(root);
  const report={outcome,base,head:before,endHead:after,tree,endTree,full,fault,proofs,steps,stat,status:change,
    skipped:suite.slice(steps.length).map(([n])=>n),dir};
  const md=['# 校园地图回归 · '+outcome,'','基线：`'+base+'`  ','运行前后工作树：`'+tree+'` → `'+endTree+'`','',
    ...steps.map(s=>'- '+(s.code===0?'PASS':'FAIL')+' ['+s.name+']('+s.log+') · '+(s.ms/1000).toFixed(1)+' s'),
    ...(report.skipped.length?['','尚未运行：'+report.skipped.join(', ')]:[]),
    ...(outcome==='STALE'?['','验证期间（包括故障演练）代码或 HEAD 改变，这轮结果不能用于交付。']:[]),
    ...(failed?['','首个失败：['+failed.name+' 原始输出]('+failed.log+')。']:[]),
    ...steps.filter(s=>['webgl','canvas','offline-html'].includes(s.name)||s.name.startsWith('probe-')).map(s=>{
      const path=s.name==='offline-html'?'offline':s.name==='canvas'?'canvas':'webgl';return '浏览器事件：['+path+' 帧、异常及堆栈]('+path+'/events.jsonl)  ';
    }),
    ...proofs.map(p=>'预期失败演练：['+p.fault+' · 原始异常]('+p.events+')  '),
    '','[完整 Git 补丁](changes.patch)（含新增文件）','','```text',stat||'无差异','```',''].join('\n');
  await Promise.all([writeFile(join(dir,'report.json'),JSON.stringify(report,null,2)+'\n'),writeFile(join(dir,'report.md'),md),writeFile(join(dir,'changes.patch'),patch)]);
  const latest=join(out,fault?'last-proof-attempt.json':'latest.json'),tmp=join(dir,'pointer.tmp');
  await writeFile(tmp,JSON.stringify({outcome,base,report:relative(root,join(dir,'report.md'))},null,2)+'\n');await rename(tmp,latest);
  console.log(outcome+' · '+join(dir,'report.md'));return report;
}
async function execute(){
  const [verb,...argv]=process.argv.slice(2);let ref,full=false;
  for(let i=0;i<argv.length;i++){if(argv[i]==='--base'&&argv[i+1])ref=argv[++i];
    else if(argv[i]==='--full')full=true;else throw Error('未知参数：'+argv[i]);}
  if(verb==='checkpoint'){
    if(full||ref)throw Error('checkpoint 不接受检查参数');
    const {sha,pending}=checkpoint(root);console.log(pending||'工作区干净，无需空提交');console.log('本地重构基线：'+sha);return;
  }
  if(!['check','watch','prove'].includes(verb))throw Error('用法：checkpoint | check | watch | prove [--base <commit>] [--full]');
  const base=baseline(root,ref),proofs=[];
  if(verb==='prove'){
    // A proof must see the exact expected failure in a real browser stack.
    // A missing browser, navigation timeout or a different assertion is not success.
    for(const [fault,code] of [['matrix','NONFINITE camera.projectionMatrix[0]'],['bounds','CAMERA_BOUNDS camera.position']]){
      const r=await attempt(base,{fault});
      const events=(await readFile(join(r.dir,'webgl','events.jsonl'),'utf8')).trim().split('\n').map(x=>JSON.parse(x));
      if(r.outcome!=='FAIL'||!events.some(e=>e.kind==='exception'&&e.message.includes(code)&&e.stack?.includes('render-assertions.js')))
        throw Error('未捕获预期的真实浏览器断言：'+code);
      proofs.push({fault,code,tree:r.tree,events:'../'+relative(join(out,'runs'),r.dir)+'/webgl/events.jsonl'});
      console.log('已验证故障捕获：'+code);
    }
  }
  let r=await attempt(base,{full,proofs});
  while(verb==='watch'&&r.outcome!=='PASS'){
    if(r.outcome!=='STALE'){
      console.log('保留失败证据；请按 report.md 的堆栈修复。检测到工作树内容变化后自动重跑，Ctrl+C 退出。');
      // Compare content, not just git status: a second edit to an already
      // modified/untracked file is also a retry. Ignore reports and screenshots.
      while(workingTree(root,out)===r.endTree)await delay(2000);
      await delay(350);
    }
    r=await attempt(base,{full});
  }
  if(r.outcome!=='PASS')process.exitCode=1;
}
execute().catch(e=>{console.error(e.stack??e);process.exitCode=1;});
