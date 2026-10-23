import {randomBytes} from 'node:crypto';
import {setTimeout as delay} from 'node:timers/promises';
import {sourceSnapshot} from './snapshot.mjs';
import {authorizedTarget, humanConfirmedLogin, latestHumanTurn, recovery} from './workflow.mjs';

const auditOps = new Set(['evidence','search_evidence','finding','coverage','snapshot','plan','report','records']);
const networkOps = new Set(['page','get','compare','request','recheck']);
const pureReads = new Set(['list','status','evidence','search_evidence','result']);
export const operations = ['open','login','resume','result','list','status','page','get','compare',
  'propose','approval','request','recheck', ...auditOps];

class TargetFailure extends Error {
  constructor(code, status, message) { super(message || code); this.code=code; this.status=status; }
}

async function boundedJson(response) {
  const reader=response.body?.getReader();
  if (!reader) throw new TargetFailure('invalid_service_response',502);
  const decoder=new TextDecoder('utf-8',{fatal:true});
  let raw='';
  try {
    while (true) {
      const {done,value}=await reader.read();
      raw+=done ? decoder.decode():decoder.decode(value,{stream:true});
      if (raw.length>1000000) throw new TargetFailure('invalid_service_response',502);
      if (done) break;
    }
    const value=JSON.parse(raw);
    if (!value || Array.isArray(value) || typeof value !== 'object') throw new Error('Invalid object');
    return value;
  } catch(error) {
    await reader.cancel().catch(()=>{});
    if (error instanceof TargetFailure) throw error;
    throw new TargetFailure('invalid_service_response',502);
  } finally {reader.releaseLock();}
}

export class TargetClient {
  constructor(gateway, {fetcher=fetch, loginWaitMs=1200000}={}) {
    if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(gateway)) throw new Error('Target service must be loopback');
    this.gateway=gateway; this.fetcher=fetcher; this.loginWaitMs=loginWaitMs;
    this.waits=new Map(); this.pausedLogins=new Map();
  }
  async call(path, body, signal, {timeout=60000, read=false}={}) {
    for (let attempt=0;;attempt++) {
      try {
        const response=await this.fetcher(this.gateway+'/internal/target-browser/'+path, {
          method:body === undefined ? 'GET':'POST',
          headers:{Authorization:`Bearer ${process.env.SEEKBRIDGE_API_KEY || ''}`, 'Content-Type':'application/json'},
          body:body === undefined ? undefined:JSON.stringify(body),
          signal:signal ? AbortSignal.any([signal,AbortSignal.timeout(timeout)]):AbortSignal.timeout(timeout),
        });
        // Bounded parser: tool results/evidence pages are intentionally finite.
        const value=await boundedJson(response);
        if (!response.ok) throw new TargetFailure(value.error?.code || 'target_unavailable',response.status,
          typeof value.error?.message === 'string' ? value.error.message.slice(0,2048):undefined);
        return value;
      } catch(error) {
        if (signal?.aborted) throw new TargetFailure('cancelled',499);
        if (!read || attempt || (error.status && error.status<500)) throw error;
        // Retry only local metadata/evidence reads. Target requests are never replayed.
      }
    }
  }
  async refresh(args, sid, exec) {
    if (!auditOps.has(args.operation) || ['snapshot','evidence','search_evidence','records'].includes(args.operation)) return;
    const plan=await this.call('audit',{session_id:sid,operation:'plan'},exec.signal);
    if (plan.manifest) {
      const record=await sourceSnapshot(exec.agent?.session.header.cwd,plan.manifest);
      await this.call('audit',{session_id:sid,operation:'snapshot',record},exec.signal);
    }
  }
  async login(sid, args, exec) {
    const key=sid+':'+(exec.agent?.session.id || 'local');
    const humanTurn=latestHumanTurn(exec.agent);
    if (this.pausedLogins.get(key) === humanTurn) return {state:'awaiting_login',session_id:sid,
      message:'Login is paused for human action. Finish login and say "Login complete" or request another attempt; do not reopen unchanged dialogs.'};
    if (this.waits.has(key)) return {state:'awaiting_login',session_id:sid,
      message:'A login wait already exists. Let it finish; do not create another request.'};
    const wait=this.waitForLogin(sid,args,exec);
    this.waits.set(key,wait);
    try {
      const state=await wait;
      if (state.state !== 'ready') {
        this.pausedLogins.set(key,humanTurn);
        if (this.pausedLogins.size>64) this.pausedLogins.delete(this.pausedLogins.keys().next().value);
      }
      return state;
    } catch(error) {this.pausedLogins.set(key,humanTurn);throw error;}
    finally {this.waits.delete(key);}
  }
  async waitForLogin(sid,args,exec) {
    let state;
    try { state=await this.call('login',{session_id:sid,path:args.path || '/'},exec.signal); }
    catch(error) {
      // The dialog may already exist after lost delivery. Inspect, never open it twice.
      const status=await this.call('action',{session_id:sid,operation:'status'},exec.signal,{read:true});
      if (status.login_state !== 'pending' || !status.login_id) throw error;
      state={state:status.login_state,login_id:status.login_id,session_id:sid,origin:status.origin};
    }
    const deadline=performance.now()+this.loginWaitMs;
    const originalHumanTurn=latestHumanTurn(exec.agent);
    while (state.state === 'pending' && performance.now()<deadline) {
      if (latestHumanTurn(exec.agent)>originalHumanTurn && humanConfirmedLogin(exec.agent,state.origin)) {
        state=await this.call('login/resume',{session_id:sid,login_id:state.login_id},exec.signal);
        break;
      }
      const started=performance.now();
      state=await this.call('login/wait',{session_id:sid,login_id:state.login_id,wait_seconds:20},
        exec.signal,{timeout:30000,read:true});
      if (state.state === 'pending' && performance.now()-started<250)
        await delay(250,undefined,exec.signal?{signal:exec.signal}:{});
    }
    if (state.state === 'ready') return {...state,
      next_step:'Compare a scoped account endpoint with anonymous access; human readiness alone does not prove authentication.'};
    return {...state,state:state.state === 'pending'?'awaiting_login':state.state,
      fallback:'The browser stays available. The human can finish login and say "Login complete" in chat; then use resume. Continue independent anonymous checks or checkpoint and report awaiting login. Do not poll with model turns.'};
  }
  async execute(args,exec={}) {
    const op=args.operation;
    if (!operations.includes(op)) return {state:'blocked',error:{code:'invalid_operation'}};
    let sid=args.session_id, actionId;
    try {
      if (op === 'open') {
        const target=authorizedTarget(exec.agent,args.url || '');
        try {
          return await this.call('register',{url:target.href,require_resume:true},exec.signal);
        } catch(error) {
          if (error.status && error.status<500) throw error;
          const sessions=await this.call('sessions',undefined,exec.signal,{read:true});
          const existing=sessions.sessions?.find(item=>item.origin === target.origin && item.opened);
          if (existing) return {...existing,recovered_existing_profile:true};
          throw error;
        }
      }
      if (op === 'list') return await this.call('sessions',undefined,exec.signal,{read:true});
      if (!/^[a-f0-9]{16}$/.test(sid || '')) throw new TargetFailure('session_required',400);
      if (op === 'login') return await this.login(sid,args,exec);
      if (op === 'resume') {
        const status=await this.call('action',{session_id:sid,operation:'status'},exec.signal,{read:true});
        if (!humanConfirmedLogin(exec.agent,status.origin)) return {state:'awaiting_login',
          message:'Only the human can confirm login. Wait for Resume testing or an explicit human "Login complete" message.'};
        return await this.call('login/resume',{session_id:sid,login_id:status.login_id},exec.signal);
      }
      if (op === 'result') {
        if (!/^[a-f0-9]{32}$/.test(args.action_id || '')) throw new TargetFailure('action_id_required',400);
        return await this.call('result',{session_id:sid,action_id:args.action_id},exec.signal,{read:true});
      }
      await this.refresh(args,sid,exec);
      if (auditOps.has(op)) {
        let record=JSON.parse(args.record || '{}');
        if (op === 'snapshot') record=await sourceSnapshot(exec.agent?.session.header.cwd,record);
        return await this.call('audit',{session_id:sid,operation:op,id:args.id || '',
          revision:args.revision ?? 0,record,offset:args.offset ?? 0,limit:args.limit ?? 48000,
          view:args.view || (op === 'search_evidence'?'body':'record'),query:args.query || ''},
          exec.signal,{read:pureReads.has(op)});
      }
      if (networkOps.has(op)) actionId=randomBytes(16).toString('hex');
      return await this.call('action',{session_id:sid,operation:op,path:args.path || '/',
        method:args.method || 'GET',body:args.body ?? null,approval_id:args.approval_id ?? null,
        evidence_id:args.evidence_id ?? null,identity:args.identity || 'authenticated',
        capture_bytes:args.capture_bytes ?? 1048576,action_id:actionId ?? null},
        exec.signal,{read:pureReads.has(op)});
    } catch(error) {
      const code=typeof error.code === 'string' ? error.code :
        (error instanceof SyntaxError?'invalid_record':error.name === 'TimeoutError'?'target_timeout':'target_transport_unavailable');
      if (actionId && !exec.signal?.aborted) {
        try {
          const receipt=await this.call('result',{session_id:sid,action_id:actionId},exec.signal,{read:true});
          if (receipt.state === 'completed') return {...receipt.result,recovered_from_receipt:true};
          return {state:'blocked',error:{code,status:error.status || 503},action_id:actionId,
            receipt,recovery:recovery(code,error.status || 503,op,actionId)};
        } catch { /* Gateway unavailable: retain locator for later recovery. */ }
      }
      return {state:'blocked',error:{code,status:error.status || 503},
        message:error instanceof TargetFailure || op === 'open' ? error.message :
          'The operation did not complete normally; no uncertain target request was replayed.',
        recovery:recovery(code,error.status || 503,op,actionId)};
    }
  }
}
