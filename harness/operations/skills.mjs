import {readdirSync,readFileSync,existsSync,lstatSync,realpathSync,mkdirSync,mkdtempSync,copyFileSync,renameSync,rmSync,writeFileSync} from 'node:fs';
import {join,relative,dirname,resolve,sep} from 'node:path';
import {homedir} from 'node:os';
import {hash} from './trace.mjs';
const valid=name=>typeof name==='string'&&/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(name)&&name.length<=64;
export function skillFiles(root){
  if(!existsSync(root)||lstatSync(root).isSymbolicLink()||realpathSync(root)!==resolve(root))throw Error('Skill root unavailable or linked.');
  const files=[];let size=0;
  function walk(directory){for(const item of readdirSync(directory,{withFileTypes:true}).sort((a,b)=>a.name<b.name?-1:1)){
    if(item.name==='__pycache__'||item.name.endsWith('.pyc'))continue;
    const path=join(directory,item.name);if(item.isSymbolicLink())throw Error('Linked skill resources require inspection.');
    if(item.isDirectory())walk(path);else if(item.isFile()){
      const data=readFileSync(path);size+=data.length;if(files.length>=512||size>8*1024*1024)throw Error('Skill inventory exceeds readiness limits.');
      files.push([relative(root,path).split(sep).join('/'),hash(data)]);
    }
  }}walk(root);return files.sort((a,b)=>a[0]<b[0]?-1:1);
}
export const skillVersion=root=>hash(JSON.stringify(skillFiles(root)));
export async function nativeSkillSnapshot(ctx,config,sessionId){
  const agents=ctx.agents.list(),agent=sessionId?agents.find(a=>a.session.id===sessionId):undefined;
  if(sessionId&&!agent)throw Error('Select a loaded session to inspect its actual skill scope.');
  const cwd=agent?.session.header.cwd||config.project;
  const labsPath=join(dirname(config.bundledSkillRoot),'skill-labs.json');
  const evaluated=existsSync(labsPath)?JSON.parse(readFileSync(labsPath,'utf8')):{};
  const snapshot=await ctx.skills.snapshot({cwd,scope:agent,signal:AbortSignal.timeout(5000)});
  const available=snapshot.skills.map(skill=>{
    let version=null;if(skill.resourceBase?.kind==='directory')try{
      version=Object.hasOwn(evaluated,skill.name)?skillVersion(skill.resourceBase.path):hash(readFileSync(join(skill.resourceBase.path,'SKILL.md')));
    }catch{}
    return {name:skill.name,provider:skill.provider,version,model_invocable:skill.invocation.modelInvocable,user_invocable:skill.invocation.userInvocable};
  });
  const roots=[join(homedir(),'.codex/skills'),join(homedir(),'.agents/skills'),...(cwd?[join(cwd,'.agents/skills')]:[])];
  const personal=[];
  for(const root of new Set(roots))if(existsSync(root)&&!lstatSync(root).isSymbolicLink())for(const folder of readdirSync(root,{withFileTypes:true}).slice(0,500)){
    if(!folder.isDirectory()||!valid(folder.name))continue;const path=join(root,folder.name);
    if(!existsSync(join(path,'SKILL.md')))continue;
    try{personal.push({id:hash(path).slice(0,24),name:folder.name,source:root.startsWith(cwd+sep)?'project':'personal_wsl',
      version:Object.hasOwn(evaluated,folder.name)?skillVersion(path):hash(readFileSync(join(path,'SKILL.md'))),
      version_kind:Object.hasOwn(evaluated,folder.name)?'bundle':'definition',integrity:'valid',dependencies:[],lab_registered:false,evaluation:{state:'not_evaluated'}});}catch{}
  }
  return {available,personal,discovery_complete:snapshot.complete,scope:agent?'session':'workspace',session_id:agent?.session.id??null,
    sessions:agents.map(a=>({id:a.session.id,parent:a.session.header.parentSessionId??null}))};
}
export function promoteSkill(config,name,expected){
  if(!valid(name)||!/^[a-f0-9]{64}$/.test(expected))throw Error('Invalid skill selection.');
  const source=join(config.bundledSkillRoot,name),root=resolve(config.managedSkillRoot),target=join(root,name);
  const files=skillFiles(source);if(hash(JSON.stringify(files))!==expected)throw Error('Skill source changed after evaluation.');
  mkdirSync(root,{recursive:true,mode:0o700});if(realpathSync(root)!==root)throw Error('Managed skill root is linked.');
  const receiptPath=join(config.stateRoot,'skill-promotions.json');let previous={};
  if(existsSync(receiptPath))previous=JSON.parse(readFileSync(receiptPath,'utf8'));
  if(existsSync(target)){
    const actual=skillVersion(target);if(actual===expected)return {state:'already_promoted',name,version:expected};
    if(previous[name]?.version!==actual)throw Error('Managed skill has local edits. Preserve and inspect them before promotion.');
  }
  const stage=mkdtempSync(join(dirname(root),'.skill-promotion-')),backup=join(stage,'previous');
  const candidate=join(stage,'candidate');mkdirSync(candidate);
  try{
    for(const [file]of files){const destination=join(candidate,file);mkdirSync(dirname(destination),{recursive:true});copyFileSync(join(source,file),destination);}
    if(skillVersion(candidate)!==expected||skillVersion(source)!==expected)throw Error('Skill changed during promotion.');
    const existed=existsSync(target);if(existed)renameSync(target,backup);
    try{renameSync(candidate,target);}catch(error){if(existed)renameSync(backup,target);throw error;}
    previous[name]={version:expected,promoted_at:Date.now()};const temporary=receiptPath+'.tmp';
    try{writeFileSync(temporary,JSON.stringify(previous),{mode:0o600});renameSync(temporary,receiptPath);}
    catch(error){renameSync(target,candidate);if(existed)renameSync(backup,target);throw error;}
    return {state:'promoted',name,version:expected};
  }finally{rmSync(stage,{recursive:true,force:true});}
}
