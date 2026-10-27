import {readdirSync,readFileSync,existsSync,lstatSync,realpathSync,mkdirSync,mkdtempSync,copyFileSync,renameSync,rmSync,writeFileSync,openSync,closeSync,fsyncSync,unlinkSync} from 'node:fs';
import {join,relative,dirname,resolve,sep} from 'node:path';
import {homedir} from 'node:os';
import {hash,parentSession} from './trace.mjs';
const valid=name=>typeof name==='string'&&/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(name)&&name.length<=64;
function owned(path){if(lstatSync(path).isSymbolicLink()||realpathSync(path)!==resolve(path))throw Error('Linked promotion storage requires review.');return path;}
function durableJSON(path,value){
  owned(dirname(path));const temp=path+'.'+Math.random().toString(36).slice(2)+'.tmp';const fd=openSync(temp,'wx',0o600);
  try{writeFileSync(fd,JSON.stringify(value));fsyncSync(fd);}finally{closeSync(fd);}
  try{renameSync(temp,path);}finally{if(existsSync(temp))unlinkSync(temp);}
}
function removeStage(stage){
  let count=0;function inspect(path){owned(path);if(++count>3000)throw Error('Promotion stage needs review.');if(lstatSync(path).isDirectory())for(const entry of readdirSync(path))inspect(join(path,entry));}
  inspect(stage);rmSync(stage,{recursive:true,force:true});
}
function promotionReceipts(path){
  if(!existsSync(path))return {};
  owned(path);if(lstatSync(path).size>262144)throw Error('Promotion receipts need review.');
  const value=JSON.parse(readFileSync(path,'utf8'));
  if(!value||typeof value!=='object'||Array.isArray(value)||Object.entries(value).some(([name,row])=>!valid(name)||!row||!/^[a-f0-9]{64}$/.test(row.version)))throw Error('Promotion receipts need review.');
  return value;
}
export function recoverPromotions(config){
  const root=resolve(config.managedSkillRoot),journalRoot=join(config.stateRoot,'skill-transactions');
  const result={recovered:[],blocked:[]};
  if(!existsSync(root))return result;
  owned(root);owned(config.stateRoot);
  const receiptPath=join(config.stateRoot,'skill-promotions.json');
  let receipts={};try{receipts=promotionReceipts(receiptPath);}catch{result.blocked.push({name:null,reason:'promotion_receipts_need_review'});return result;}
  const tracked=new Set();
  if(existsSync(journalRoot))for(const file of readdirSync(journalRoot).filter(f=>f.endsWith('.json')))try{const path=owned(join(journalRoot,file));if(lstatSync(path).size>16384)throw Error('Oversized transaction.');tracked.add(JSON.parse(readFileSync(path,'utf8')).stage);}catch{}
  // Earlier releases had no journal. Restore only a unique receipt-verified
  // previous bundle; retain every candidate file for explicit inspection.
  for(const entry of readdirSync(dirname(root),{withFileTypes:true}).filter(e=>e.name.startsWith('.skill-promotion-')).slice(0,64)){
    if(tracked.has(entry.name))continue;
    const stage=join(dirname(root),entry.name),backup=join(stage,'previous');
    if(!existsSync(backup))continue;
    try{
      owned(stage);const previous=skillVersion(backup),owners=Object.keys(receipts).filter(name=>receipts[name].version===previous);
      if(owners.length!==1)throw Error('Unidentified previous bundle.');
      const name=owners[0],target=join(root,name);
      if(existsSync(target)){if(skillVersion(target)===previous)continue;throw Error('Retained skill differs.');}
      mkdirSync(journalRoot,{recursive:true,mode:0o700});owned(journalRoot);
      durableJSON(join(journalRoot,hash(stage).slice(0,32)+'.json'),{name,stage:entry.name,previous,next:'0'.repeat(64),legacy:true});
    }catch{result.blocked.push({name:null,reason:'legacy_promotion_backup_needs_review'});}
  }
  if(!existsSync(journalRoot))return result;
  owned(journalRoot);
  for(const file of readdirSync(journalRoot).filter(f=>/^[a-f0-9]{32}\.json$/.test(f)).slice(0,64)){
    let tx;
    try{
      const journal=join(journalRoot,file);owned(journal);tx=JSON.parse(readFileSync(journal,'utf8'));
      if(!valid(tx.name)||!/^\.skill-promotion-[A-Za-z0-9_-]+$/.test(tx.stage)||!/^[a-f0-9]{64}$/.test(tx.next)||
          !(tx.previous===null||/^[a-f0-9]{64}$/.test(tx.previous)))throw Error('Invalid promotion transaction.');
      const stage=join(dirname(root),tx.stage),target=join(root,tx.name),backup=join(stage,'previous'),candidate=join(stage,'candidate');
      if(!existsSync(stage)){
        if(existsSync(target)&&skillVersion(target)===(receipts[tx.name]?.version===tx.next?tx.next:tx.previous)){unlinkSync(journal);continue;}
        throw Error('Promotion stage is missing.');
      }
      owned(stage);const installed=existsSync(target)?skillVersion(target):null;
      if(tx.legacy===true){
        if(installed!==null&&installed!==tx.previous)throw Error('Installed skill changed.');
        if(installed===null){if(!existsSync(backup)||skillVersion(backup)!==tx.previous)throw Error('Previous skill unavailable.');renameSync(backup,target);}
        unlinkSync(journal);result.recovered.push(tx.name);continue;
      }
      if(receipts[tx.name]?.version===tx.next){if(installed!==tx.next)throw Error('Committed skill changed.');}
      else {
        if(installed===tx.next){if(existsSync(candidate))throw Error('Ambiguous candidate.');renameSync(target,candidate);}
        else if(installed!==null&&installed!==tx.previous)throw Error('Installed skill has local edits.');
        if(tx.previous!==null&&(!existsSync(target)||skillVersion(target)!==tx.previous)){
          if(!existsSync(backup)||skillVersion(backup)!==tx.previous)throw Error('Previous skill unavailable.');
          renameSync(backup,target);
        }
      }
      removeStage(stage);unlinkSync(journal);result.recovered.push(tx.name);
    }catch{result.blocked.push({name:tx?.name||null,reason:'promotion_transaction_needs_review'});}
  }
  return result;
}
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
  let projectRoot=cwd?resolve(cwd):null;
  if(projectRoot)for(let directory=projectRoot;;directory=dirname(directory)){
    if(existsSync(join(directory,'.git'))){projectRoot=directory;break;}
    if(dirname(directory)===directory)break;
  }
  const projectRoots=projectRoot?[join(projectRoot,'.agents/skills'),join(projectRoot,'.dsh/skills')]:[];
  const roots=[join(homedir(),'.codex/skills'),join(homedir(),'.agents/skills'),
    join(process.env.DSH_HOME||join(homedir(),'.dsh'),'skills'),
    ...(process.env.AGENTS_HOME?[join(process.env.AGENTS_HOME,'skills')]:[]),...projectRoots];
  // Effective directory resources reveal configured roots that are not defaults.
  for(const skill of snapshot.skills)if(skill.resourceBase?.kind==='directory'){
    const root=dirname(skill.resourceBase.path);
    if(root!==config.managedSkillRoot&&root!==config.bundledSkillRoot)roots.push(root);
  }
  const personal=[];
  for(const root of new Set(roots))if(existsSync(root)&&!lstatSync(root).isSymbolicLink())for(const folder of readdirSync(root,{withFileTypes:true}).slice(0,500)){
    if(!folder.isDirectory()||!valid(folder.name))continue;const path=join(root,folder.name);
    if(!existsSync(join(path,'SKILL.md')))continue;
    try{personal.push({id:hash(path).slice(0,24),name:folder.name,source:projectRoots.includes(root)?'project':'personal_wsl',
      version:Object.hasOwn(evaluated,folder.name)?skillVersion(path):hash(readFileSync(join(path,'SKILL.md'))),
      version_kind:Object.hasOwn(evaluated,folder.name)?'bundle':'definition',integrity:'valid',dependencies:[],lab_registered:false,evaluation:{state:'not_evaluated'}});}catch{}
  }
  return {available,personal,discovery_complete:snapshot.complete,scope:agent?'session':'workspace',session_id:agent?.session.id??null,
    sessions:agents.map(a=>({id:a.session.id,parent:parentSession(a.session.header)}))};
}
export function promoteSkill(config,name,expected){
  if(!valid(name)||!/^[a-f0-9]{64}$/.test(expected))throw Error('Invalid skill selection.');
  const source=join(config.bundledSkillRoot,name),root=resolve(config.managedSkillRoot),target=join(root,name);
  const files=skillFiles(source);if(hash(JSON.stringify(files))!==expected)throw Error('Skill source changed after evaluation.');
  mkdirSync(root,{recursive:true,mode:0o700});if(realpathSync(root)!==root)throw Error('Managed skill root is linked.');
  const recovery=recoverPromotions(config);
  if(recovery.blocked.some(row=>!row.name||row.name===name))throw Error('Resolve the retained promotion transaction before promoting this skill.');
  const receiptPath=join(config.stateRoot,'skill-promotions.json');let previous={};
  previous=promotionReceipts(receiptPath);
  if(existsSync(target)){
    const actual=skillVersion(target);if(actual===expected)return {state:'already_promoted',name,version:expected};
    if(previous[name]?.version!==actual)throw Error('Managed skill has local edits. Preserve and inspect them before promotion.');
  }
  const stage=mkdtempSync(join(dirname(root),'.skill-promotion-')),backup=join(stage,'previous');
  const journalRoot=join(config.stateRoot,'skill-transactions');mkdirSync(journalRoot,{recursive:true,mode:0o700});
  const journal=join(journalRoot,hash(stage).slice(0,32)+'.json');
  const candidate=join(stage,'candidate');mkdirSync(candidate);
  try{
    for(const [file]of files){const destination=join(candidate,file);mkdirSync(dirname(destination),{recursive:true});copyFileSync(join(source,file),destination);}
    if(skillVersion(candidate)!==expected||skillVersion(source)!==expected)throw Error('Skill changed during promotion.');
    const existed=existsSync(target);
    durableJSON(journal,{name,stage:stage.split(sep).at(-1),previous:existed?skillVersion(target):null,next:expected});
    if(existed)renameSync(target,backup);
    renameSync(candidate,target);
    previous[name]={version:expected,promoted_at:Date.now()};durableJSON(receiptPath,previous);
    removeStage(stage);unlinkSync(journal);
    return {state:'promoted',name,version:expected};
  }catch(error){
    if(existsSync(journal))recoverPromotions(config);
    else if(existsSync(stage))removeStage(stage);
    throw error;
  }
}
