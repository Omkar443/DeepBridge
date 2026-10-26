import test from 'node:test';
import assert from 'node:assert/strict';
import {noticeLabels,publishRecovery,recoveryNotice} from '../harness/recovery-ui/notices.mjs';
import {installRecoveryUI} from '../harness/recovery-ui/presentation.mjs';
import {gatewayStream} from '../harness/project-memory/transport.mjs';
import {readdirSync,readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';

test('all gateway progress reasons are accepted by the managed recovery contract',()=>{
  const reasons=new Set(['invalid_tool_response']);
  function inspect(directory) {
    for (const entry of readdirSync(directory,{withFileTypes:true})) {
      const path=join(directory,entry.name);
      if(entry.isDirectory() && entry.name!=='__pycache__') inspect(path);
      else if(entry.isFile() && entry.name.endsWith('.py')) {
        for(const match of readFileSync(path,'utf8').matchAll(/RetryNotice\(\s*[^,)]+,\s*["']([^"']+)["']/g))
          reasons.add(match[1]);
      }
    }
  }
  inspect(fileURLToPath(new URL('../app/',import.meta.url)));
  for(const reason of reasons) assert(recoveryNotice({reason,attempt:1}),reason);
});

test('recovery uses log-only events and renders exact safe reasons',()=>{
  const events=[];const agent={session:{append:(type,data)=>events.push({type,data})}};
  assert.equal(publishRecovery(agent,{reason:'waiting_verification',attempt:1,secret:'must not pass'}),true);
  assert.deepEqual(events,[{type:'deepbridge/recovery',data:{reason:'waiting_verification',attempt:1}}]);
  assert.equal(recoveryNotice({reason:'arbitrary page content',attempt:1}),null);
  assert.equal(publishRecovery({session:{append(){throw Error('disk full');}}},{reason:'waiting_login',attempt:1}),false);
  let definition,Renderer;
  installRecoveryUI({uiConversation:{events:{register:d=>{definition=d;}}},slots:{
    inject:(_slot,fn)=>fn(),register:(_slot,view)=>{Renderer=view;}}},
    {createElement:(tag,props,text)=>({tag,props,text})},noticeLabels);
  const event={type:'deepbridge/recovery',seq:12,data:events[0].data};
  assert.deepEqual(definition.match(event),{id:'12',role:'start'});
  const context={key:'key',id:'12',state:definition.start({}, {event}),start:{location:{kind:'session'}}};
  const node=definition.buildViewNode(context),row=Renderer({node});
  assert.equal(row.props['data-deepbridge-recovery'],'waiting_verification');
  assert.match(row.text,/normal website verification/);
  assert.equal(row.props.role,'note');
  assert.equal(definition.match({type:'user/message',seq:13,data:event.data}),null);
});

test('typed recovery is separate from model output and cannot execute tools',async()=>{
  const notices=[];
  const stream=[{object:'seekbridge.recovery',reason:'invalid_tool_response',attempt:2},
    {choices:[{index:0,delta:{content:'Checked.'},finish_reason:'stop'}]}]
    .map(value=>'data: '+JSON.stringify(value)+'\n\n').join('')+'data: [DONE]\n\n';
  const chunks=await Array.fromAsync(gatewayStream({messages:[]},{gateway:'http://127.0.0.1:8002',
    session:'fixture',epoch:0,onRecovery:n=>notices.push(n)},async()=>new Response(stream,
    {headers:{'content-type':'text/event-stream'}})));
  assert.deepEqual(notices,[{reason:'invalid_tool_response',attempt:2}]);
  assert.equal(chunks.filter(c=>c.type==='text-delta').map(c=>c.text).join(''),'Checked.');
  assert.equal(chunks.some(c=>c.type==='reasoning-delta'||c.type==='tool-call-delta'),false);
  assert.equal(chunks.at(-1).reason.kind,'stop');
});

test('multipart delivery notices support the full bounded transfer and activation',async()=>{
  const notices=[];
  assert(recoveryNotice({reason:'context_transfer_part',attempt:512}));
  assert(recoveryNotice({reason:'context_transfer_activate',attempt:513}));
  assert.equal(recoveryNotice({reason:'context_transfer_part',attempt:513}),null);
  assert.equal(recoveryNotice({reason:'context_transfer_activate',attempt:514}),null);
  assert.equal(recoveryNotice({reason:'invalid_tool_response',attempt:513}),null);
  const frames=[{object:'seekbridge.recovery',reason:'context_transfer_part',attempt:512},
    {object:'seekbridge.recovery',reason:'context_transfer_activate',attempt:513},
    {choices:[{index:0,delta:{content:'Activated.'},finish_reason:'stop'}]}];
  const stream=frames.map(value=>'data: '+JSON.stringify(value)+'\n\n').join('')+
    'data: [DONE]\n\n';
  const chunks=await Array.fromAsync(gatewayStream({messages:[]},{gateway:'http://127.0.0.1:8002',
    session:'fixture',epoch:0,onRecovery:n=>notices.push(n)},async()=>new Response(stream,
    {headers:{'content-type':'text/event-stream'}})));
  assert.equal(notices.length,2);
  assert.equal(chunks.at(-1).reason.kind,'stop');
  assert.equal(chunks.filter(c=>c.type==='text-delta').map(c=>c.text).join(''),'Activated.');
});

test('repeated recovery notices cannot extend the absolute request deadline',async()=>{
  let timer,streamController;
  const response=new Response(new ReadableStream({start(controller){
    streamController=controller;
    timer=setInterval(()=>controller.enqueue(new TextEncoder().encode('data: '+JSON.stringify({
      object:'seekbridge.recovery',reason:'network_wait_existing_response',attempt:1})+'\n\n')),5);
  },cancel(){clearInterval(timer);}}),{headers:{'content-type':'text/event-stream'}});
  const chunks=await Array.fromAsync(gatewayStream({messages:[]},{gateway:'http://127.0.0.1:8002',
    session:'fixture',epoch:0,requestTimeoutMs:50,idleTimeoutMs:50},async(_url,{signal})=>{
      signal.addEventListener('abort',()=>{clearInterval(timer);streamController.error(new Error('aborted'));},{once:true});
      return response;
    }));
  assert.equal(chunks.at(-1).reason.failure.code,'TIMEOUT');
  assert.equal(chunks.some(c=>c.type==='text-delta'),false);
});
