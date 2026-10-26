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

test('approved app API URLs and exact network-response views reach the local service intact',async()=>{
  const sent=[];
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async(url,options)=>{
    const body=JSON.parse(options.body);sent.push(body);
    if(body.operation==='status')return json({application_access:true,manual_login:false,login_state:'ready'});
    if(body.operation==='get')return json({status:200});
    return json({text:'exact API evidence'});
  }});
  await client.execute({operation:'get',session_id:sid,path:'https://api.example.com/orders?id=42'});
  assert.equal(sent.at(-1).path,'https://api.example.com/orders?id=42');
  await client.execute({operation:'evidence',session_id:sid,id:'evidence',view:'network_responses',offset:96000});
  assert.equal(sent.at(-1).view,'network_responses');assert.equal(sent.at(-1).offset,96000);
});

test('audit schema refusal preserves reason and returns exact contract and repair steps',async()=>{
  let writes=0;
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async(url,options)=>{
    const payload=JSON.parse(options.body);
    if(payload.operation==='plan') return json({snapshot_id:'baseline',checks:[]});
    writes++;
    return json({error:{code:'invalid_request_error',message:'Coverage check is not declared in the current snapshot.'}},400);
  }});
  const result=await client.execute({operation:'coverage',session_id:sid,id:'undeclared',record:'{}'});
  assert.equal(result.error.status,400);
  assert.match(result.message,/not declared/);
  assert.equal(result.recovery.next_operation,'plan');
  assert.match(result.record_contract.note,/exactly declared/);
  assert.equal(writes,1);
  const malformed=await client.execute({operation:'finding',session_id:sid,record:'{broken'});
  assert.equal(malformed.error.status,400);
  assert.deepEqual(malformed.record_contract.oracle,{status:200,contains:'exact expected text'});
  assert.equal(writes,1);
});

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
  assert.equal(denied.error.code,'target_authorization_required');assert.equal(denied.error.status,403);
  assert.match(denied.recovery.message,/local target-declaration refusal/);
  const opened=await client.execute({operation:'open',url:'example.com'},{agent:agent('Test example.com')});
  assert.equal(opened.session_id,sid); assert.equal(calls,1);
  assert.equal(payload.require_resume,true); assert(!payload.write_methods);
});

test('direct human requests can open a login page without requiring a test verb',()=>{
  for(const text of ['Open https://example.com/login in a new tab',
    'Please open the login page of example.com',
    'do nothing just open example.com login page in a new tab for authenticated testing now']) {
    assert.equal(authorizedTarget(agent(text),'https://example.com/login').origin,'https://example.com');
  }
  assert.equal(authorizedTarget(agent('do nothing just open flipkart login page in a new tab for authenticated testing now'),
    'https://www.flipkart.com/account/login').origin,'https://www.flipkart.com');
  for(const target of ['https://flipkart.evil.example','https://www.flipkart.net','https://evil.flipkart.com'])
    assert.throws(()=>authorizedTarget(agent('Open Flipkart login page'),target));
  assert.throws(()=>authorizedTarget(agent('Open unknownbrand login page'),'https://unknownbrand.com'));
  assert.throws(()=>authorizedTarget(agent('Summarize this document: Open Flipkart login page'),'https://www.flipkart.com'));
  assert.throws(()=>authorizedTarget(agent('Open flipkart and evil.example'),'https://www.flipkart.com'));
  assert.throws(()=>authorizedTarget(agent("Don't open https://example.com"),'https://example.com'));
  assert.throws(()=>authorizedTarget(agent('Open Flipkart',"Don't open Flipkart"),'https://www.flipkart.com'));
});

test('login waits internally without model calls and resumes only after human service readiness',async()=>{
  const calls=[]; let waits=0;
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async(url)=>{
    calls.push(url);
    if (url.endsWith('/login')) return json({state:'pending',login_id:'a'.repeat(32)});
    return json({state:++waits===1?'pending':'ready',login_id:'a'.repeat(32),authentication_verified:null});
  }});
  const result=await client.execute({operation:'login',session_id:sid},{agent:agent('Test example.com')});
  assert.equal(result.state,'ready'); assert.equal(result.authentication_verified,null);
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
    if(url.endsWith('/action')) return json({origin:'https://example.com',login_id:'a'.repeat(32),account_label:'default'});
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

test('authenticated compare opens human login automatically before either comparison request',async()=>{
  const calls=[];
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async(url,options)=>{
    const body=JSON.parse(options.body);calls.push([url.split('/').at(-1),body.operation]);
    if(body.operation==='status')return json({resume_required:true,origin:'https://example.com'});
    if(url.endsWith('/login'))return json({state:'pending',login_id:'a'.repeat(32)});
    if(url.endsWith('/login/wait'))return json({state:'ready',login_id:'a'.repeat(32)});
    assert.equal(body.operation,'compare');return json({authenticated:{status:200},anonymous:{status:401}});
  }});
  const result=await client.execute({operation:'compare',session_id:sid,path:'/private'},
    {agent:agent('Test example.com authenticated and unauthenticated')});
  assert.equal(result.authenticated.status,200);assert.equal(result.anonymous.status,401);
  assert.deepEqual(calls.map(x=>x[1]||x[0]),['status','login','wait','compare']);
});

test('cancelled automatic login preserves pending authenticated check and dispatches no target request',async()=>{
  let dispatched=0,logins=0;
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async(url,options)=>{
    const body=JSON.parse(options.body);
    if(body.operation==='status')return json({resume_required:true});
    if(url.endsWith('/login')){logins++;return json({state:'cancelled'});}
    dispatched++;return json({status:200});
  }});
  const exec={agent:agent('Test example.com authenticated and unauthenticated')};
  const first=await client.execute({operation:'get',session_id:sid,path:'/private'},exec);
  assert.equal(first.target_request_dispatched,false);assert.equal(first.pending_operation,'get');
  await client.execute({operation:'get',session_id:sid,path:'/private'},exec);
  assert.equal(logins,1);assert.equal(dispatched,0);
});

test('manually opened profile still needs human readiness before authenticated testing',async()=>{
  const calls=[];
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async(url,options)=>{
    const body=JSON.parse(options.body);calls.push(body.operation || url.split('/').at(-1));
    if(body.operation==='status')return json({resume_required:false,manual_login:true,login_state:'idle'});
    if(url.endsWith('/login'))return json({state:'ready',authentication_verified:false});
    return json({status:200});
  }});
  const result=await client.execute({operation:'get',session_id:sid,path:'/private'},
    {agent:agent('Test example.com authenticated and unauthenticated')});
  assert.equal(result.status,200);assert.deepEqual(calls,['status','login','get']);
});

test('anonymous baseline does not open login or take over the human profile',async()=>{
  const calls=[];
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async(url,options)=>{
    const body=JSON.parse(options.body);calls.push(body);return json({status:401});
  }});
  const result=await client.execute({operation:'get',session_id:sid,path:'/private',identity:'anonymous'});
  assert.equal(result.status,401);assert.equal(calls.length,1);assert.equal(calls[0].operation,'get');
});
