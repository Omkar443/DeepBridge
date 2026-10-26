import {test} from 'node:test';
import assert from 'node:assert/strict';
import {deadlineOptions, gatewayStream, sessionIdentity, sseData} from '../harness/project-memory/transport.mjs';

const options = {messages: [{role: 'user', content: [{type: 'text', text: 'Exact 🔍 evidence'}]}]};
const route = {gateway: 'http://127.0.0.1:8002', session: sessionIdentity('project-a', 'agent-a'), epoch: 12};
function packet(delta, finish_reason = null) {
  return `data: ${JSON.stringify({choices: [{index: 0, delta, finish_reason}]})}\n\n`;
}
function response(text, fragment = false) {
  const bytes = new TextEncoder().encode(text);
  return new Response(fragment ? new ReadableStream({start(c) {
    for (let i=0;i<bytes.length;i++) c.enqueue(bytes.slice(i,i+1)); c.close();
  }}) : text, {headers: {'Content-Type': 'text/event-stream'}});
}
async function collect(text, fragment = false) {
  return Array.fromAsync(gatewayStream(options, route, async () => response(text, fragment)));
}

test('session-aware transport preserves exact prompt and isolates project/agent identities', async () => {
  assert.notEqual(route.session, sessionIdentity('project-b', 'agent-a'));
  assert.notEqual(route.session, sessionIdentity('project-a', 'agent-b'));
  const chunks = await Array.fromAsync(gatewayStream(options, route, async (url, init) => {
    assert.equal(url, 'http://127.0.0.1:8002/v1/chat/completions');
    assert.equal(init.headers['x-deepbridge-session'], route.session);
    assert.equal(init.headers['x-deepbridge-epoch'], '12');
    assert.equal(JSON.parse(init.body).messages[0].content, 'Exact 🔍 evidence');
    return response(packet({content: 'Complete 🔍'}) + packet({}, 'stop') + 'data: [DONE]\n\n');
  }));
  assert.equal(chunks.at(-1).reason.kind, 'stop');
});

test('fragmented UTF-8 SSE preserves reasoning, progress, and parallel tools', async () => {
  const calls = [0,1].map(index => ({index, id: `call_${index}`, type: 'function',
    function: {name: 'read', arguments: JSON.stringify({path: `file-${index}`})}}));
  const chunks = await collect(': keep-alive\n\n' + packet({reasoning_content: 'Actual 🔍 thinking'}) +
    packet({content: 'Evidence contradicts the hypothesis.'}) + packet({tool_calls: calls}) +
    packet({}, 'tool_calls') + 'data: [DONE]\n\n', true);
  const blocks = chunks.filter(c => c.type === 'block-end').map(c => c.block);
  assert.deepEqual(blocks.map(b => b.type), ['reasoning','text','tool-call','tool-call']);
  assert.equal(blocks[0].text, 'Actual 🔍 thinking');
  assert.equal(blocks[2].arguments, '{"path":"file-0"}');
  assert.equal(chunks.at(-1).reason.kind, 'tool-calls');
});

test('missing DONE, terminal choice, malformed tools, or truncated frames cannot succeed', async () => {
  const cases = [packet({content: 'partial'}), packet({content:'x'}) + 'data: [DONE]\n\n',
    packet({}, 'tool_calls') + 'data: [DONE]\n\n',
    packet({tool_calls:[{index:0,id:'call_a',type:'function',function:{name:'read',arguments:'invalid'}}]}) +
      packet({},'tool_calls') + 'data: [DONE]\n\n', 'data: {incomplete'];
  for (const text of cases) {
    const chunks = await collect(text);
    assert.equal(chunks.at(-1).reason.kind, 'error');
    assert.equal(chunks.at(-1).reason.failure.code, 'TRANSPORT');
    assert.equal(chunks.filter(c => c.type === 'finish').length, 1);
  }
});

test('typed HTTP context, auth, throttling and stream errors do not replay requests', async () => {
  for (const [status, kind, code] of [[400,'context_length_exceeded','CONTEXT_WINDOW_EXCEEDED'],
    [401,'authentication_required','AUTH'],[429,'message_frequency_rejected','RATE_LIMIT']]) {
    let calls = 0;
    const chunks = await Array.fromAsync(gatewayStream(options, route, async () => {
      calls++;
      return new Response(JSON.stringify({error:{code:kind,message:'Fixture failure'}}),
        {status, headers:{'Retry-After':'30','Content-Type':'application/json'}});
    }));
    assert.equal(calls,1);
    assert.equal(chunks.at(-1).reason.failure.code,code);
    assert.match(chunks.at(-1).reason.failure.message,/30 seconds/);
  }
  const chunks = await collect(packet({content:'partial'}) + 'data: {"error":{"code":"generation_timeout","message":"Timed out"}}\n\n');
  assert.equal(chunks.at(-1).reason.failure.code,'TIMEOUT');
});

test('consumer cancellation cancels the upstream reader', async () => {
  let cancelled = false;
  const stream = new ReadableStream({start(c) {
    c.enqueue(new TextEncoder().encode('data: "one"\n\n'));
  }, cancel() {cancelled = true;}});
  const reader = sseData(stream);
  assert.equal((await reader.next()).value,'"one"');
  await reader.return();
  assert.equal(cancelled,true);
});

test('reasoning-only or promise-only invalid terminal streams fail explicitly', async () => {
  const chunks = await collect(packet({reasoning_content: 'Let me compose carefully.'}) +
    packet({}, 'stop') + 'data: [DONE]\n\n');
  assert.equal(chunks.at(-1).reason.kind, 'error');
  assert.equal(chunks.filter(c => c.type === 'finish').length, 1);
});

test('idle data watchdog cancels a stalled stream even if heartbeat comments continue', async () => {
  let cancelled = false;
  let heartbeat;
  const chunks = await Array.fromAsync(gatewayStream(options, {...route, idleTimeoutMs: 35}, async (_url, init) => {
    return new Response(new ReadableStream({start(c) {
      c.enqueue(new TextEncoder().encode(packet({reasoning_content: 'Working.'})));
      heartbeat = setInterval(() => c.enqueue(new TextEncoder().encode(': keep-alive\n\n')), 5);
      init.signal.addEventListener('abort', () => {clearInterval(heartbeat); c.error(new Error('aborted'));});
    }, cancel() {cancelled = true; clearInterval(heartbeat);}}), {headers: {'Content-Type':'text/event-stream'}});
  }));
  assert.equal(chunks.at(-1).reason.failure.code, 'TIMEOUT');
  assert.match(chunks.at(-1).reason.failure.message, /stopped producing data/);
  clearInterval(heartbeat);
});

test('many sequential tool turns preserve unique identities and terminal settlement', async () => {
  for (let turn=0;turn<300;turn++) {
    const chunks = await collect(packet({tool_calls:[{index:0,id:`call_${turn}`,type:'function',
      function:{name:'read',arguments:JSON.stringify({turn})}}]}) + packet({},'tool_calls') + 'data: [DONE]\n\n');
    assert.equal(chunks.at(-1).reason.kind, 'tool-calls');
    assert.equal(chunks.filter(c => c.type === 'block-end')[0].block.id, `call_${turn}`);
  }
});

test('managed transport covers the gateway recovery budget despite older shorter idle config', async () => {
  const timers=deadlineOptions({requestTimeoutMs:200,idleTimeoutMs:60},
    {transport_timeout_ms:250});
  assert.deepEqual(timers,{requestTimeoutMs:250,idleTimeoutMs:250});
  let heartbeat,answer,aborts=0;
  const chunks=await Array.fromAsync(gatewayStream(options,{...route,...timers},async (_url,init)=>
    new Response(new ReadableStream({start(c){
      c.enqueue(new TextEncoder().encode(packet({reasoning_content:'Working.'})));
      heartbeat=setInterval(()=>c.enqueue(new TextEncoder().encode(': recovery wait\n\n')),10);
      answer=setTimeout(()=>{
        clearInterval(heartbeat);
        c.enqueue(new TextEncoder().encode(packet({content:'Recovered'})+packet({},'stop')+'data: [DONE]\n\n'));
        c.close();
      },110);
      init.signal.addEventListener('abort',()=>{aborts++;clearInterval(heartbeat);clearTimeout(answer);});
    }}),{headers:{'Content-Type':'text/event-stream'}})));
  assert.equal(chunks.at(-1).reason.kind,'stop');
  assert.equal(chunks.filter(c=>c.type==='text-delta').map(c=>c.text).join(''),'Recovered');
  assert.equal(aborts,1); // Final cleanup only; the valid response completed.
});

test('managed transport still ends a permanent stall at its absolute deadline', async () => {
  let ended=false;
  const timers=deadlineOptions({requestTimeoutMs:60,idleTimeoutMs:20});
  const chunks=await Array.fromAsync(gatewayStream(options,{...route,...timers},async (_url,init)=>
    new Response(new ReadableStream({start(c){
      c.enqueue(new TextEncoder().encode(packet({reasoning_content:'Working.'})));
      init.signal.addEventListener('abort',()=>{ended=true;c.error(new Error('aborted'));});
    }}),{headers:{'Content-Type':'text/event-stream'}})));
  assert.equal(chunks.at(-1).reason.failure.code,'TIMEOUT');
  assert.equal(ended,true);
});
