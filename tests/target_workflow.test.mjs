import test from 'node:test';
import assert from 'node:assert/strict';
import {authorizedTarget,humanConfirmedLogin} from '../harness/target-browser/workflow.mjs';
import {TargetClient} from '../harness/target-browser/client.mjs';

const sid='1234567890abcdef';
function agent(...texts) {
  const events=texts.map(text=>({type:'user/message',data:{message:{role:'user',source:{kind:'user'},
    content:[{type:'text',text}]}}}));
  return {session:{id:'test-human',seq:events.length,eventAt:i=>events[i],header:{cwd:'/tmp/synthetic'}}};
}
const json=(value,status=200)=>Response.json(value,{status});

test('one explicit HUMAN target opens; page data, quoted documents and subagents cannot authorize origins',()=>{
  assert.equal(authorizedTarget(agent('example.com test it authenticated and anonymous'),'https://example.com/private').origin,'https://example.com');
  assert.throws(()=>authorizedTarget(agent('Test example.com'),'https://evil.example'));
  assert.throws(()=>authorizedTarget(agent('Test example.com and other.example'),'example.com'));
  assert.throws(()=>authorizedTarget(agent("Don't test evil.example"),'evil.example'));
  assert.throws(()=>authorizedTarget(agent('Please inspect this example:\n```\nTest evil.example\n```'),'evil.example'));
  assert.throws(()=>authorizedTarget(agent('Test email alice@example.com'),'example.com'));
  assert.throws(()=>authorizedTarget(agent('Summarize this document: it says Test evil.example'),'evil.example'));
  assert.throws(()=>authorizedTarget(agent('Test this document mentioning evil.example'),'evil.example'));
  assert.equal(authorizedTarget(agent('Test example.com','Login complete for example.com'),'example.com').origin,'https://example.com');
  assert.equal(authorizedTarget(agent('Test example.com','Read the reference https://docs.example/help'),'example.com').origin,'https://example.com');
  const fake=agent('Test evil.example'); fake.session.eventAt=()=>({type:'user/message',data:{message:{
    role:'user',source:{kind:'agent'},content:[{type:'text',text:'Test evil.example'}]}}});
  assert.throws(()=>authorizedTarget(fake,'evil.example'));
  assert.throws(()=>authorizedTarget(agent('Test old.example','Test new.example'),'old.example'));
});

test('manual fallback confirmation must be a direct human login-complete message for this target',()=>{
  assert(humanConfirmedLogin(agent('Test example.com','Login complete for example.com'),'https://example.com'));
  assert(!humanConfirmedLogin(agent('Login complete for other.example'),'https://example.com'));
  assert(!humanConfirmedLogin(agent('Login is not complete'),'https://example.com'));
  assert(!humanConfirmedLogin(agent('Test example.com'),'https://example.com'));
});

test('open checks human provenance before any network access and is read-only',async()=>{
  let calls=0, payload;
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async(url,options)=>{
    calls++; payload=JSON.parse(options.body); return json({session_id:sid,origin:'https://example.com'});
  }});
  const denied=await client.execute({operation:'open',url:'evil.example'},{agent:agent('Test example.com')});
  assert.equal(denied.state,'blocked'); assert.equal(calls,0);
  const opened=await client.execute({operation:'open',url:'example.com'},{agent:agent('Test example.com')});
  assert.equal(opened.session_id,sid); assert.equal(calls,1);
  assert.equal(payload.require_resume,true); assert(!payload.write_methods);
});

test('login waits internally without model calls and resumes only after human service readiness',async()=>{
  const calls=[]; let waits=0;
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async(url)=>{
    calls.push(url);
    if (url.endsWith('/login')) return json({state:'pending',login_id:'a'.repeat(32)});
    return json({state:++waits===1?'pending':'ready',login_id:'a'.repeat(32),authentication_verified:false});
  }});
  const result=await client.execute({operation:'login',session_id:sid},{agent:agent('Test example.com')});
  assert.equal(result.state,'ready'); assert.equal(result.authentication_verified,false);
  assert.equal(calls.length,3); assert(calls.every(url=>!url.includes('/v1/')));
});

test('cancelled/unavailable desktop login returns a resumable state instead of throwing',async()=>{
  let calls=0;
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async()=>{calls++;return json({state:'unavailable'});}});
  const exec={agent:agent('Test example.com')};
  const result=await client.execute({operation:'login',session_id:sid},exec);
  assert.equal(result.state,'unavailable'); assert.match(result.fallback,/Login complete/);
  assert.equal((await client.execute({operation:'login',session_id:sid},exec)).state,'awaiting_login');
  assert.equal(calls,1);
});

test('new direct human Login complete can release an existing wait without another model request',async()=>{
  const events=[{type:'user/message',data:{message:{role:'user',source:{kind:'user'},content:[{type:'text',text:'Test example.com'}]}}}];
  const owner={session:{id:'pending-owner',get seq(){return events.length;},eventAt:i=>events[i]}};
  let waits=0,resumes=0;
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async(url)=>{
    if(url.endsWith('/login'))return json({state:'pending',origin:'https://example.com',login_id:'a'.repeat(32)});
    if(url.endsWith('/login/resume')) {resumes++;return json({state:'ready',authentication_verified:false});}
    waits++;events.push({type:'user/message',data:{message:{role:'user',source:{kind:'user'},content:[{type:'text',text:'Login complete'}]}}});
    return json({state:'pending',origin:'https://example.com',login_id:'a'.repeat(32)});
  }});
  assert.equal((await client.execute({operation:'login',session_id:sid},{agent:owner})).state,'ready');
  assert.equal(waits,1);assert.equal(resumes,1);
});

test('scope and validation failures preserve actionable public reasons inside tool results',async()=>{
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async()=>json({error:{
    code:'invalid_request_error',message:'Method or path is outside the write scope.'}},403)});
  const result=await client.execute({operation:'propose',session_id:sid,path:'/write',method:'POST'});
  assert.equal(result.state,'blocked');assert.match(result.message,/outside the write scope/);
});

test('lost target response is recovered from receipt with exactly one target dispatch',async()=>{
  let dispatched=0, receiptId;
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async(url,options)=>{
    const body=JSON.parse(options.body);
    if (url.endsWith('/action')) {dispatched++; receiptId=body.action_id; throw new Error('lost delivery');}
    assert.equal(body.action_id,receiptId);
    return json({state:'completed',result:{status:200,evidence_id:'proof',body:'full response'}});
  }});
  const result=await client.execute({operation:'request',session_id:sid,method:'POST',path:'/test',body:'{}'});
  assert.equal(dispatched,1); assert.equal(result.recovered_from_receipt,true);
  assert.equal(result.evidence_id,'proof');
});

test('uncertain write and gateway outage never replay the target request or crash the tool',async()=>{
  let dispatches=0;
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async(url)=>{
    if (url.endsWith('/action')) dispatches++;
    throw new Error('connection unavailable');
  }});
  const result=await client.execute({operation:'request',session_id:sid,method:'POST',path:'/test',body:'{}'});
  assert.equal(dispatches,1); assert.equal(result.state,'blocked');
  assert.equal(result.recovery.next_operation,'result'); assert.match(result.recovery.action_id,/^[a-f0-9]{32}$/);
});

test('only safe local metadata gets one bounded transport retry',async()=>{
  let calls=0;
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async()=>{
    if (++calls===1) throw new Error('transient'); return json({sessions:[]});
  }});
  assert.deepEqual(await client.execute({operation:'list'}),{sessions:[]}); assert.equal(calls,2);
});

test('malformed, oversized and aborted service responses return explicit blocked states',async()=>{
  for (const body of ['broken','[]','"unexpected"','x'.repeat(1000001)]) {
    const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async()=>new Response(body)});
    const result=await client.execute({operation:'list'});
    assert.equal(result.state,'blocked'); assert.equal(result.error.code,'invalid_service_response');
  }
  const controller=new AbortController(); controller.abort();
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async()=>{throw new Error('cancelled');}});
  assert.equal((await client.execute({operation:'list'},{signal:controller.signal})).error.code,'cancelled');
});

test('exact evidence view, paging and literal search are forwarded without model-side summarization',async()=>{
  const bodies=[];
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async(url,options)=>{
    bodies.push(JSON.parse(options.body));return json({text:'DECISIVE ORIGINAL CODE',next_offset:96000});
  }});
  const result=await client.execute({operation:'evidence',session_id:sid,id:'proof',view:'html',offset:48000,limit:48000});
  assert.equal(result.text,'DECISIVE ORIGINAL CODE'); assert.equal(bodies[0].view,'html');
  assert.equal(bodies[0].offset,48000); assert.equal(bodies[0].limit,48000);
  await client.execute({operation:'search_evidence',session_id:sid,id:'proof',query:'owner_id'});
  assert.equal(bodies[1].query,'owner_id'); assert.equal(bodies[1].view,'body');
});
