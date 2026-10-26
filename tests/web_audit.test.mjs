import test from 'node:test';
import assert from 'node:assert/strict';
import {TargetClient} from '../harness/target-browser/client.mjs';

test('web audit requires an existing declared session and never forwards a target URL',async()=>{
  let calls=0;
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async()=>{calls++;return Response.json({});}});
  const result=await client.auditWorkflow({command:'run',session_id:'https://unapproved.test'},{});
  assert.equal(result.state,'blocked');assert.equal(calls,0);
});

test('durable workflow calls preserve structured input and refuse redirects',async()=>{
  const sent=[];
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async(url,args)=>{
    sent.push({url,args});return Response.json({progress:{counts:{reviewed:1}},next:null});
  }});
  await client.auditWorkflow({command:'run',session_id:'a'.repeat(16),record:'{}',limit:3},{});
  assert.equal(sent.length,1);assert.equal(sent[0].args.redirect,'error');
  assert.equal(JSON.parse(sent[0].args.body).limit,3);
  assert.ok(sent[0].url.endsWith('/target-browser/workflow'));
});

test('lost workflow response instructs status inspection without resubmission',async()=>{
  let calls=0;
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async()=>{calls++;throw Error('lost');}});
  const result=await client.auditWorkflow({command:'run',session_id:'a'.repeat(16)},{});
  assert.equal(calls,1);assert.equal(result.next_command,'status');
});
