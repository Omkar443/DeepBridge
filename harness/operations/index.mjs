import {nativeActivity,allJobs} from './activity.mjs';
import {mkdirSync,existsSync,readFileSync,writeFileSync,unlinkSync} from 'node:fs';
import {join} from 'node:path';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {fileURLToPath} from 'node:url';
import {hash,namespace,parentSession} from './trace.mjs';
import {lastConfirmedAction} from './archive.mjs';
import {nativeSkillSnapshot,promoteSkill,recoverPromotions} from './skills.mjs';
export const name='deepbridge-operations';
export const inject=['webServer','connection','agents','sessions','jobs','sessionPersistence','skills','workspaceRegistry'];
export async function gatewayRequest(config,path,body,fetcher=fetch) {
  let response;
  try {
    response=await fetcher(config.gateway+'/internal/operations/'+path,{method:body?'POST':'GET',redirect:'error',
      headers:{Authorization:'Bearer '+(process.env.SEEKBRIDGE_API_KEY||''),'Content-Type':'application/json'},
      body:body?JSON.stringify(body):undefined,signal:AbortSignal.timeout(path==='skills'?15000:5000)});
  } catch {
    throw Error(body?'Gateway connection interrupted. Inspect the operation receipt before retrying a submitted change.':
      'The Windows gateway is unavailable. Start or reconnect DeepBridge; this panel will retry automatically.');
  }
  let value;
  try{value=await response.json();}catch{throw Error('Gateway returned an unreadable response. Reconnect DeepBridge and inspect receipts before retrying changes.');}
  if(!response.ok)throw Error(typeof value.error?.message==='string'?value.error.message.slice(0,240):'Gateway operation unavailable ('+response.status+').');
  return value;
}
export function apply(ctx,config) {
  if(!/^http:\/\/127\.0\.0\.1:\d+$/.test(config.gateway))throw Error('Operations requires the owned gateway.');
  mkdirSync(config.stateRoot,{recursive:true,mode:0o700});
  let promotionRecovery=recoverPromotions(config);
  const pending=join(config.stateRoot,'update-request.json'),draining=join(config.stateRoot,'draining');
  const idle=()=>!ctx.get?.('agentLoop')?.cleanupState?.().blocked&&!ctx.agents.list().some(a=>a.status!=='idle'||a.inbox.nextTurn.length||a.inbox.nextStep.length)&&
    !allJobs(ctx).some(j=>['running','stopping'].includes(j.status));
  ctx.on('agent/pre-step',(_event,next)=>{if(existsSync(draining))throw Error('A verified update is reconnecting Harness.');return next();});
  async function gateway(path,body) {
    return gatewayRequest(config,path,body);
  }
  async function dispatch(body) {
    if(body.op==='rehearsals')return gateway('rehearsals');
    const rehearsalOps={create_rehearsal:'create',preview_rehearsal:'preview',run_rehearsal:'run',remove_rehearsal:'remove'};
    if(Object.hasOwn(rehearsalOps,body.op))return gateway('rehearsals/'+rehearsalOps[body.op],body.change);
    if(body.op==='retest')return gateway('retest');
    const retestOps={compare_evidence:'compare',review_evidence:'review',prepare_report:'prepare',export_report:'export',retest_checkpoint:'checkpoint'};
    if(Object.hasOwn(retestOps,body.op))return gateway('retest/'+retestOps[body.op],body.change);
    if(body.op==='budgets')return gateway('budgets');
    if(body.op==='save_budget')return gateway('budgets/policy',body.change);
    if(body.op==='skills'){
      promotionRecovery=recoverPromotions(config);
      const [value,native]=await Promise.all([gateway('skills'),nativeSkillSnapshot(ctx,config,body.session_id)]);
      return {...value,native,promotion_recovery:promotionRecovery};
    }
    if(body.op==='evaluate_skill')return gateway('skills/evaluate',{name:body.name,version:body.version});
    if(body.op==='promote_skill'){
      await gateway('skills/promote',{name:body.name,version:body.version});
      return promoteSkill(config,body.name,body.version);
    }
    if(body.op==='snapshot') {
      const native=nativeActivity(ctx);let remote;
      try{remote={state:'connected',...await gateway('status')};}
      catch{remote={state:'unavailable',requests:[],workers:[],active_workers:null,queued_requests:null};}
      let update={state:'unavailable'};try{update=await gateway('updates');}catch{}
      const resultPath=join(config.stateRoot,'update-result.json');let result=null;
      if(existsSync(resultPath))try{result=JSON.parse(readFileSync(resultPath,'utf8'));}catch{}
      if(result?.state==='gateway_verified_native_pending' && result.candidate===config.nativeVersion && update.running===result.candidate && remote.state==='connected') {
        result={...result,state:'completed',native_health_verified:true};writeFileSync(resultPath,JSON.stringify(result),{mode:0o600});
      }
      return {native:{...native,version:config.nativeVersion},gateway:remote,update:{...update,result,pending:existsSync(pending),native_idle:idle()},observed_at:Date.now()};
    }
    if(body.op==='recovery') {
      const value=await gateway('recovery');
      const stored=await ctx.sessionPersistence.list();
      const archived=new Set(ctx.workspaceRegistry.archivedSessionIds);
      return {...value,live:nativeActivity(ctx).sessions,chats:stored.slice(-200).map(item=>({id:item.header.id,parent:parentSession(item.header),
        archived:archived.has(item.header.id),origin:item.header.origin??null,
        session_key:hash(namespace({header:item.header,id:item.header.id})),project:item.header.cwd??null,
        last_action:lastConfirmedAction(config.archiveRoot,item.header)}))};
    }
    if(body.op==='recover')return gateway('recovery/action',body.action);
    if(body.op==='stage')return gateway('updates/stage',{});
    if(body.op==='queue_update') {
      const state=await gateway('updates');
      if(state.state!=='validated'||state.candidate!==body.candidate||state.disk!==body.candidate)
        throw Error('Staged source changed. Stage and validate the current code again.');
      try{await promisify(execFile)(process.execPath,['--experimental-vm-modules',fileURLToPath(new URL('./validate.mjs',import.meta.url)),config.releaseRoot,body.candidate],{timeout:10000,maxBuffer:32768});}
      catch{throw Error('Staged JavaScript validation failed or timed out. Active work was preserved.');}
      writeFileSync(pending,JSON.stringify({candidate:body.candidate,created_at:Date.now()}),{flag:'wx',mode:0o600});
      return {state:'waiting_for_idle'};
    }
    if(body.op==='cancel_update') {
      if(existsSync(draining))throw Error('Update activation has already begun.');
      if(existsSync(pending))unlinkSync(pending);return {state:'cancelled'};
    }
    if(body.op==='update_admission') {
      const value=JSON.parse(readFileSync(pending,'utf8'));
      if(value.candidate!==body.candidate||!idle())return {idle:false};
      const state=await gateway('updates');
      if(!idle()||!state.idle)return {idle:false};
      if(state.state!=='validated'||state.candidate!==body.candidate||state.disk!==body.candidate)
        throw Error('Staged update changed; cancel and stage again.');
      writeFileSync(draining,body.candidate,{flag:'wx',mode:0o600});return {idle:true};
    }
    throw Error('Unknown operations request.');
  }
  ctx.effect(()=>ctx.webServer.register({kind:'exact',path:'/api/deepbridge-operations',handler:async(req,res)=>{
    res.setHeader('Content-Type','application/json');res.setHeader('Cache-Control','no-store');
    const denied=ctx.connection.requestRejection(req);
    if(denied!==undefined){res.writeHead(denied);res.end('{}');return;}
    if(req.method!=='POST'||!/^application\/json(?:;|$)/i.test(req.headers['content-type']||'')){
      res.writeHead(405);res.end('{}');return;}
    try {
      let raw='';for await(const chunk of req){raw+=chunk;if(Buffer.byteLength(raw)>16384)throw Error('Request too large.');}
      res.end(JSON.stringify(await dispatch(JSON.parse(raw))));
    }catch(error){res.writeHead(409);res.end(JSON.stringify({error:String(error.message).slice(0,240)}));}
  }}));
}
