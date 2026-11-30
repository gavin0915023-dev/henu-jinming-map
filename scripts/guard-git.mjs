import {spawnSync} from 'node:child_process';
import {existsSync,mkdtempSync,copyFileSync,rmSync,rmdirSync} from 'node:fs';
import {join,resolve} from 'node:path';
export const baselineRef='refs/worktree/campus-guard/baseline';
export function git(root,args,{env={},codes=[0],raw=false}={}){
  const r=spawnSync('git',['-c','core.quotepath=false',...args],{cwd:root,env:{...process.env,...env},windowsHide:true,maxBuffer:64*1024*1024});
  if(r.error||!codes.includes(r.status))throw Error('git '+args[0]+': '+(r.error?.message||r.stderr.toString().trim()||'exit '+r.status));
  return raw?r.stdout:r.stdout.toString('utf8');
}
export const head=root=>git(root,['rev-parse','HEAD']).trim();
export const status=root=>git(root,['status','--porcelain=v1','--untracked-files=all']).trimEnd();
export function checkpoint(root){
  const pending=status(root);
  for(const flag of ['MERGE_HEAD','CHERRY_PICK_HEAD','REVERT_HEAD','rebase-merge','rebase-apply']){
    if(existsSync(resolve(root,git(root,['rev-parse','--git-path',flag]).trim())))throw Error('Git 操作进行中，保留现场：'+flag);
  }
  if(git(root,['ls-files','-u']))throw Error('仍有未解决的冲突，未创建快照');
  if(pending){
    git(root,['add','-A','--','.']);
    git(root,['commit','-m','chore(wip): auto-checkpoint before refactor']);
  }
  if(status(root))throw Error('创建快照时工作区又有改动，未移动基线；请核对同一工作树中的编辑');
  const sha=head(root);
  git(root,['update-ref','--create-reflog','-m','campus guard: before refactor',baselineRef,sha]);
  return {sha,pending};
}
export function baseline(root,ref=baselineRef){
  let sha;try{sha=git(root,['rev-parse','--verify','--end-of-options',ref+'^{commit}']).trim();}
  catch{throw Error('没有可用基线 '+ref+'；重构前先运行 npm run guard:checkpoint，或使用 --base <commit>。');}
  git(root,['merge-base','--is-ancestor',sha,'HEAD']);
  return sha;
}
// Snapshot the exact working tree, including new files. The user's real index
// and staged/unstaged split are never changed when checking or reporting.
export function workingTree(root,scratch){
  const dir=mkdtempSync(join(scratch,'index-')),index=join(dir,'index'),env={GIT_INDEX_FILE:index};
  try{
    const real=git(root,['rev-parse','--path-format=absolute','--git-path','index']).trim();
    if(existsSync(real))copyFileSync(real,index);else git(root,['read-tree','HEAD'],{env});
    git(root,['add','-A','--','.'],{env});
    return git(root,['write-tree'],{env}).trim();
  }finally{rmSync(index,{force:true});rmSync(index+'.lock',{force:true});rmdirSync(dir);}
}
