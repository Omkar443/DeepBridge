import {hash,namespace,turnTrace,turnStart,turnTraceAtTime,parentSession} from './trace.mjs';
import {noticeLabels,recoveryResolved} from '../recovery-ui/notices.mjs';
const label=value=>typeof value==='string'&&/^[\w.:-]{1,100}$/.test(value)?value:null;
export function sessionActivity(session,agent,now=Date.now()) {
  let last=null,started=turnStart(session)?.time??null,recovery=null;const tools=new Map(),recent=[];
  for(let i=Math.max(0,session.seq-1000);i<session.seq;i++) {
    const event=session.eventAt(i);if(!event)continue;
    if(['turn/start','assistant/chunk','tool/call','tool/result'].includes(event.type))recovery=null;
    if(event.type==='tool/call') {
      const id=event.data.callId??event.data.id??event.data.toolCallId??String(event.seq);
      const item={id:hash(String(id)).slice(0,24),tool:label(event.data.name)||'tool',seq:event.seq,
        trace_id:turnTrace(session,i+1),state:'running',started_at:event.time};
      tools.set(id,item);recent.push(item);last=item;
    }
    if(event.type==='tool/result') {
      const block=event.data.message?.content?.find(b=>b.type==='tool-result');
      const id=event.data.callId??event.data.id??event.data.toolCallId??block?.toolCallId;
      const item=tools.get(id);
      if(item){item.state='confirmed';item.receipt={session:session.id,seq:event.seq};item.finished_at=event.time;last=item;}
    }
    if(event.type==='deepbridge/recovery'&&Object.hasOwn(noticeLabels,event.data?.reason))
      recovery={reason:event.data.reason,seq:event.seq,trace_id:turnTrace(session,i+1),at:event.time};
  }
  if(recovery&&recoveryResolved(session,recovery.seq))recovery=null;
  const running=agent?.status==='running',queued=(agent?.inbox.nextTurn.length||0)+(agent?.inbox.nextStep.length||0);
  const waitingTool=recent.findLast(t=>t.state==='running'&&t.started_at>=started);
  return {id:session.id,parent:parentSession(session.header),project:session.header.cwd??null,
    session_key:hash(namespace(session)),trace_id:turnTrace(session),state:running?'running':agent?'idle':'persisted',
    queued_prompts:queued,elapsed_seconds:running&&started!==null?Math.max(0,(now-started)/1000):0,
    wait_reason:running?(waitingTool?'tool_execution':recovery&&recovery.at>=started?recovery.reason:'model_or_request_preparation'):queued?'queued_prompt':null,
    last_action:last,tools:recent.slice(-20),recovery};
}
export function nativeActivity(ctx,now=Date.now()) {
  const agents=ctx.agents.list(),sessions=ctx.sessions.list();
  return {sessions:sessions.slice(-200).map(s=>sessionActivity(s,agents.find(a=>a.session.id===s.id),now)),
    jobs:allJobs(ctx).slice(-100).map(j=>({id:String(j.id),owner:j.ownerSession??null,state:j.status,
      kind:label(j.kind)||'job',elapsed_seconds:Math.max(0,(now-j.startedAt)/1000),
      trace_id:jobTrace(sessions.find(s=>s.id===j.ownerSession),j.startedAt)})),
    truncated:sessions.length>200};
}
export function allJobs(ctx) {
  const jobs=new Map();
  for(const owner of [undefined,...ctx.agents.list()])for(const job of ctx.jobs.list(owner))jobs.set(String(job.id),job);
  return [...jobs.values()];
}
function jobTrace(session,startedAt) {
  if(!session)return null;
  return turnTraceAtTime(session,startedAt);
}
