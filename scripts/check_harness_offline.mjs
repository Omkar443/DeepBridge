// Offline end-to-end check: real installed Harness, real filesystem tools,
// project archives and handoffs; only the model HTTP source is synthetic.
import {createServer} from 'node:http';
import {spawn} from 'node:child_process';
import {resolve, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const reads = Number(process.env.SEEKBRIDGE_SOAK_READS || 160);
if (!Number.isInteger(reads) || reads < 6 || reads > 1000) throw new Error('Invalid soak length');
const packet = (delta, finish_reason=null) => `data: ${JSON.stringify({choices:[{index:0,delta,finish_reason}]})}\n\n`;
let phase = 'soak', calls = 0, tokens = [], sawResults = false, maxPromptChars = 0;
let leakedRecovery = false, preflightFaults = 0;
const server = createServer(async (req,res) => {
  try {
    let raw=''; for await (const part of req) raw+=part;
    const body=JSON.parse(raw || '{}');
    leakedRecovery ||= JSON.stringify(body.messages || []).includes('deepbridge/recovery');
    if (req.url === '/internal/context-budget') {
      if(preflightFaults++ === 0) {req.socket.destroy();return;}
      if(preflightFaults === 2) {
        res.writeHead(503,{'Content-Type':'application/json'});
        res.end(JSON.stringify({error:{code:'relay_reconnecting',message:'Synthetic reconnect'}}));return;
      }
      const size=JSON.stringify(body).length;
      maxPromptChars=Math.max(maxPromptChars,size);
      res.writeHead(200,{'Content-Type':'application/json'});
      res.end(JSON.stringify({serialized_chars:size,limit_chars:900000,handoff_chars:900000,fits:size<=900000}));
      return;
    }
    if (req.url !== '/v1/chat/completions') {res.writeHead(404);res.end();return;}
    // Harness may ask for a session title outside the managed agent stream.
    // It must not advance the synthetic tool conversation.
    if (!req.headers['x-deepbridge-session']) {
      res.writeHead(200,{'Content-Type':'text/event-stream'});
      res.end(packet({content:'Synthetic reliability check'})+packet({},'stop')+'data: [DONE]\n\n');
      return;
    }
    calls++;
    const results=body.messages.filter(m=>m.role==='tool').map(m=>m.content || '').join('\n');
    const found=[...results.matchAll(/MARK_[0-9a-f]{24}/g)].map(m=>m[0]);
    for(const token of found) if(!tokens.includes(token)) tokens.push(token);
    sawResults ||= found.length>0;
    res.writeHead(200,{'Content-Type':'text/event-stream'});
    if(calls===1) res.write('data: '+JSON.stringify({object:'seekbridge.recovery',reason:'invalid_tool_response',attempt:2})+'\n\n');
    res.write(packet({reasoning_content:'Let me compose carefully.'}));
    if (phase === 'reasoning-only') {
      res.end(packet({},'stop')+'data: [DONE]\n\n'); return;
    }
    if (phase === 'truncated') {res.end();return;}
    let call;
    if(calls<=reads) call={name:'read',arguments:{file_path:`stage-${(calls-1)%6}.txt`}};
    else if(calls===reads+1) call={name:'write',arguments:{file_path:'verification.txt',content:tokens.join('/')}};
    else if(calls===reads+2) call={name:'read',arguments:{file_path:'verification.txt'}};
    if(call) res.end(packet({tool_calls:[{index:0,id:`offline_${calls}`,type:'function',function:{
      name:call.name,arguments:JSON.stringify(call.arguments)}}]})+packet({},'tool_calls')+'data: [DONE]\n\n');
    else res.end(packet({content:tokens.join('/')})+packet({},'stop')+'data: [DONE]\n\n');
  } catch {res.writeHead(500);res.end();}
});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const port=server.address().port;
const reports=[];
try {
  for(phase of ['soak','reasoning-only','truncated']) {
    calls=0;tokens=[];sawResults=false;maxPromptChars=0;leakedRecovery=false;preflightFaults=0;
    const child=spawn(process.execPath,['scripts/check_harness_session.mjs'],{cwd:root,
      env:{...process.env,SEEKBRIDGE_TEST_GATEWAY:`http://127.0.0.1:${port}/v1`},stdio:['ignore','pipe','pipe']});
    let output='',errors=''; child.stdout.on('data',d=>output+=d);child.stderr.on('data',d=>errors+=d);
    const timer=setTimeout(()=>child.kill('SIGTERM'),180000);
    const code=await new Promise(r=>child.once('exit',r));clearTimeout(timer);
    let result;try{result=JSON.parse(output.trim().split('\n').at(-1));}catch{}
    const passed=!leakedRecovery && preflightFaults>=3 && result?.recoveryNotices >= 3 && (phase==='soak' ?
      code===0 && result?.passed && sawResults && calls===reads+3 :
      code===1 && result?.readCalls===0 && calls===1);
    reports.push({scenario:phase,passed,modelRequests:calls,readCalls:result?.readCalls,
      handoffs:result?.handoffs,recoveryNotices:result?.recoveryNotices,preflightFaultsRecovered:2,reasonKind:result?.reasonKind,failureCode:result?.failureCode,
      maxPromptChars,expectedExplicitFailure:phase!=='soak',stderrBytes:Buffer.byteLength(errors)});
    if(!passed) break;
  }
} finally {await new Promise(r=>server.close(r));}
console.log(JSON.stringify({passed:reports.length===3 && reports.every(r=>r.passed),reports}));
process.exitCode=reports.length===3 && reports.every(r=>r.passed)?0:1;
