import test from 'node:test';
import assert from 'node:assert/strict';
import {TargetClient} from '../harness/target-browser/client.mjs';
import {humanConfirmedLogin} from '../harness/target-browser/workflow.mjs';
function agent(text){return {session:{id:'human',seq:1,eventAt:()=>({type:'user/message',data:{role:'user',
  source:{kind:'user'},content:[{type:'text',text}]}})}};}

test('same-origin account login confirmations cannot release another account',()=>{
  const owner=agent('Login complete account-a');
  assert(humanConfirmedLogin(owner,'https://example.com','account-a'));
  assert(!humanConfirmedLogin(owner,'https://example.com','account-b'));
  assert(!humanConfirmedLogin(owner,'https://example.com','default',true));
  assert(!humanConfirmedLogin(agent('Login complete'),'https://example.com','account-a'));
  assert(!humanConfirmedLogin(agent('Login complete'),'https://example.com','default',true));
  assert(humanConfirmedLogin(agent('Login complete default'),'https://example.com','default',true));
  assert(humanConfirmedLogin(agent('Login complete'),'https://example.com'));
});

test('open forwards account labels and never recovers a different same-origin profile',async()=>{
  const seen=[];
  const client=new TargetClient('http://127.0.0.1:8002',{fetcher:async(url,init)=>{
    seen.push(init.body && JSON.parse(init.body));
    if(url.endsWith('/register')) return Response.json({error:{code:'browser_unavailable',message:'fixture'}},{status:503});
    return Response.json({sessions:[{session_id:'a'.repeat(16),origin:'https://example.com',opened:true,account_label:'account-a'}]});
  }});
  const result=await client.execute({operation:'open',url:'example.com',account_label:'account-b',role_label:'member'},
    {agent:agent('Test example.com authenticated and anonymous')});
  assert.equal(result.state,'blocked');
  assert.equal(result.recovered_existing_profile,undefined);
  assert.equal(seen[0].account_label,'account-b');
  assert.equal(seen[0].role_label,'member');
});
