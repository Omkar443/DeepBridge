import test from 'node:test';
import assert from 'node:assert/strict';
import {sessionActivity,nativeActivity,allJobs} from '../harness/operations/activity.mjs';
import {turnTrace} from '../harness/operations/trace.mjs';
import {publishProgress} from '../harness/recovery-ui/notices.mjs';
import {gatewayStream} from '../harness/project-memory/transport.mjs';
import {lastConfirmedAction} from '../harness/operations/archive.mjs';
import {promoteSkill,skillVersion} from '../harness/operations/skills.mjs';
import {hash} from '../harness/operations/trace.mjs';
import {gatewayRequest,apply as installOperations} from '../harness/operations/index.mjs';
import {DatabaseSync} from 'node:sqlite';
import {mkdtempSync,mkdirSync,writeFileSync,rmSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';

test('changed disk source cannot queue a previously validated release',async()=>{
  const root=mkdtempSync(join(tmpdir(),'update-queue-')),oldFetch=globalThis.fetch;
  let handler,status=200,result;
  globalThis.fetch=async()=>Response.json({state:'validated',candidate:'a'.repeat(64),disk:'b'.repeat(64)});
  try {
    installOperations({on(){},effect:fn=>fn(),connection:{requestRejection(){}},
      webServer:{register:entry=>{handler=entry.handler;return()=>{};}}},
      {gateway:'http://127.0.0.1:1',stateRoot:root,managedSkillRoot:join(root,'skills')});
    const req={method:'POST',headers:{'content-type':'application/json'},async *[Symbol.asyncIterator](){yield JSON.stringify({op:'queue_update',candidate:'a'.repeat(64)});}};
    await handler(req,{setHeader(){},writeHead:n=>{status=n;},end:value=>{result=JSON.parse(value);}});
    assert.equal(status,409);assert.match(result.error,/Staged source changed/);
  }finally{globalThis.fetch=oldFetch;rmSync(root,{recursive:true,force:true});}
});

function session(events=[]) {return {id:'synthetic',header:{cwd:'/project'},seq:events.length,eventAt:i=>({...events[i],seq:i})};}
test('gateway outage explains recovery without replaying reads or submitted changes',async()=>{
  let calls=0;
  const unavailable=async()=>{calls++;throw new TypeError('fetch failed');};
  const config={gateway:'http://127.0.0.1:1'};
  await assert.rejects(gatewayRequest(config,'rehearsals',undefined,unavailable),/Windows gateway is unavailable/);
  await assert.rejects(gatewayRequest(config,'rehearsals/run',{id:'fixture'},unavailable),/Inspect the operation receipt/);
  assert.equal(calls,2);
  const healthy=await gatewayRequest(config,'rehearsals',undefined,async()=>Response.json({fixtures:[]}));
  assert.deepEqual(healthy,{fixtures:[]});
});
test('one turn trace links tools, confirmed receipt and recovery without tool payloads',()=>{
  const value=session([{type:'turn/start',time:1000,data:{}},{type:'tool/call',time:1100,data:{callId:'call',name:'read',arguments:'PRIVATE'}},
    {type:'tool/result',time:1200,data:{message:{content:[{type:'tool-result',toolCallId:'call',content:'PRIVATE'}]}}},{type:'deepbridge/recovery',time:1300,data:{reason:'waiting_login'}}]);
  const agent={status:'running',inbox:{nextTurn:[],nextStep:[]},session:value};
  const snapshot=sessionActivity(value,agent,4000);
  assert.equal(snapshot.tools[0].state,'confirmed');assert.equal(snapshot.tools[0].receipt.seq,2);
  assert.equal(snapshot.tools[0].trace_id,snapshot.trace_id);
  assert.equal(snapshot.recovery.trace_id,snapshot.trace_id);assert.equal(snapshot.wait_reason,'waiting_login');
  assert(!JSON.stringify(snapshot).includes('PRIVATE'));
  assert.equal(nativeActivity({agents:{list:()=>[agent]},sessions:{list:()=>[value]},jobs:{list:()=>[]}}).sessions.length,1);
});
test('idle checks see parent-owned and child-owned jobs as well as unowned jobs',()=>{
  const parent={id:'parent'},child={id:'child'};
  const ctx={agents:{list:()=>[parent,child]},jobs:{list:owner=>[{id:'shared',status:'completed'},
    ...(owner?.id==='child'?[{id:'child-job',status:'running',ownerSession:'child'}]:[])]}};
  assert.equal(allJobs(ctx).length,2);assert(allJobs(ctx).some(j=>j.status==='running'));
});
test('current SDK parentSession lineage is visible in activity',()=>{
  const child=session();child.header.parentSession='parent';
  assert.equal(sessionActivity(child,null).parent,'parent');
});

test('long turns and old owned jobs retain elapsed time and the original trace',()=>{
  const events=[{type:'turn/start',time:1000,data:{}}];
  for(let i=1;i<4100;i++)events.push({type:'llm/retry',time:1000+i,data:{}});
  const value=session(events),agent={status:'running',session:value,inbox:{nextTurn:[],nextStep:[]}};
  const expected=hash(value.id+'\0'+0).slice(0,32);
  const result=sessionActivity(value,agent,11000);
  assert.equal(result.elapsed_seconds,10);assert.equal(result.trace_id,expected);
  const snapshot=nativeActivity({agents:{list:()=>[agent]},sessions:{list:()=>[value]},
    jobs:{list:()=>[{id:'job',ownerSession:value.id,status:'running',startedAt:1100}]}},11000);
  assert.equal(snapshot.jobs[0].trace_id,expected);
  events.push({type:'turn/start',time:12000,data:{}});
  value.seq=events.length;
  assert.notEqual(turnTrace(value),expected);assert.equal(turnTrace(value,4100),expected);
});

test('actual stream deltas resolve old recovery waits without adding session events',async()=>{
  const events=[{type:'turn/start',time:1000,data:{}},{type:'deepbridge/recovery',time:1100,data:{reason:'waiting_login'}}];
  const value=session(events),agent={status:'running',session:value,inbox:{nextTurn:[],nextStep:[]}};
  assert.equal(sessionActivity(value,agent).wait_reason,'waiting_login');
  await Array.fromAsync(gatewayStream({messages:[]},{gateway:'http://127.0.0.1:8002',session:'synthetic',epoch:0,
    onProgress:()=>publishProgress(agent)},async()=>new Response('data: {"choices":[{"index":0,"delta":{"content":"resumed"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n',{headers:{'Content-Type':'text/event-stream'}})));
  assert.equal(value.seq,2);assert.equal(sessionActivity(value,agent).wait_reason,'model_or_request_preparation');
  events.push({type:'deepbridge/recovery',time:1200,data:{reason:'waiting_transport'}});value.seq=events.length;
  assert.equal(sessionActivity(value,agent).wait_reason,'waiting_transport');
});
test('transport propagates the native turn trace without modifying model messages',async()=>{
  const trace=turnTrace(session()),input={messages:[]};let sent;
  await Array.fromAsync(gatewayStream(input,{gateway:'http://127.0.0.1:8002',session:'synthetic',epoch:0,traceId:trace},async(_url,options)=>{
    sent=options;return new Response('data: {"choices":[{"index":0,"delta":{"content":"ok"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n',{headers:{'Content-Type':'text/event-stream'}});
  }));
  assert.equal(sent.headers['x-deepbridge-trace'],trace);assert(!sent.body.includes(trace));
});
test('persisted recovery receipt matches its original native turn without returning payloads',()=>{
  const root=mkdtempSync(join(tmpdir(),'deepbridge-operations-'));
  try {
    const header={id:'synthetic',cwd:'/project'},directory=join(root,hash(header.cwd));mkdirSync(directory);
    const path=join(directory,'project.sqlite'),db=new DatabaseSync(path);
    db.exec('CREATE TABLE events(session TEXT,seq INTEGER,type TEXT,json TEXT)');
    const insert=db.prepare('INSERT INTO events VALUES(?,?,?,?)');
    const events=[{type:'turn/start',data:{}},{type:'tool/call',data:{callId:'one',name:'read',arguments:'PRIVATE'}},
      {type:'tool/result',data:{message:{content:[{type:'tool-result',toolCallId:'one',content:'PRIVATE'}]}}}];
    events.forEach((event,seq)=>insert.run(header.id,seq,event.type,JSON.stringify(event)));db.close();
    const value=lastConfirmedAction(root,header);
    assert.equal(value.receipt.seq,2);assert.equal(value.trace_id,turnTrace(session(events)));assert.equal(value.tool,'read');
    assert(!JSON.stringify(value).includes('PRIVATE'));
    writeFileSync(path,'corrupt database');assert.equal(lastConfirmedAction(root,header).state,'archive_unavailable');
  } finally {rmSync(root,{recursive:true,force:true});}
});
test('promotion publishes exact validated bytes and preserves locally edited installed skills',()=>{
  const root=mkdtempSync(join(tmpdir(),'skill-promotion-'));
  try{
    const config={bundledSkillRoot:join(root,'source'),managedSkillRoot:join(root,'managed/skills'),stateRoot:join(root,'state')};
    const source=join(config.bundledSkillRoot,'owned-check');mkdirSync(source,{recursive:true});mkdirSync(config.stateRoot);
    const content='---\nname: owned-check\ndescription: synthetic\n---\noriginal';writeFileSync(join(source,'SKILL.md'),content);
    const first=skillVersion(source);assert.equal(promoteSkill(config,'owned-check',first).state,'promoted');
    const installed=join(config.managedSkillRoot,'owned-check');assert.equal(skillVersion(installed),first);
    writeFileSync(join(installed,'SKILL.md'),content+' local edit');writeFileSync(join(source,'SKILL.md'),content+' source update');
    assert.throws(()=>promoteSkill(config,'owned-check',skillVersion(source)),/local edits/);
    assert.throws(()=>promoteSkill(config,'owned-check',first),/changed/);
    assert.throws(()=>promoteSkill(config,'../escape',first),/Invalid/);
  }finally{rmSync(root,{recursive:true,force:true});}
});
