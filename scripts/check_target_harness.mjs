// Real installed Harness -> real Windows target service/browser. Offline model by default.
// --live uses the normally authenticated DeepSeek gateway. Login readiness is simulated
// ONLY for the disposable local account, never for a real user's account or verification.
import {createServer} from 'node:http';
import {spawn,spawnSync} from 'node:child_process';
import {readFileSync,writeFileSync,mkdirSync,copyFileSync,symlinkSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {randomBytes} from 'node:crypto';
import {createInterface} from 'node:readline';

const root=resolve('.'), live=process.argv.includes('--live');
const recoveryCheck=process.argv.includes('--recovery');
const spaOnly=process.argv.includes('--spa-only');
const spaCheck=process.argv.includes('--spa')||spaOnly;
const entry=process.env.SEEKBRIDGE_DSH_ENTRY;
if (!entry) throw new Error('Set SEEKBRIDGE_DSH_ENTRY to the installed Harness lib/bin.js');
const windowsRoot=spawnSync('wslpath',['-w',root],{encoding:'utf8'}).stdout.trim();
const python=join(root,'.venv/Scripts/python.exe');
const fixtureScript=windowsRoot+'\\scripts\\target_workflow_fixture.py';
const key=live ? readFileSync('.data/seekbridge-api-key','utf8').trim():'SYNTHETIC_LOCAL_FIXTURE';
const fixture=spawn(python,[fixtureScript],{cwd:root,stdio:['pipe','pipe','ignore']});
fixture.stdin.on('error',()=>{});
fixture.stdin.write(JSON.stringify({key,close_after_register:recoveryCheck,spa:spaCheck})+'\n');
let fixtureInfo, harness, outerError;
const ready=new Promise((resolve,reject)=>{
  const lines=createInterface({input:fixture.stdout});
  const timer=setTimeout(()=>reject(new Error('Fixture startup timed out')),30000);
  lines.once('line',line=>{clearTimeout(timer);try{resolve(JSON.parse(line));}catch{reject(new Error('Invalid fixture startup'));}});
  fixture.once('error',error=>{clearTimeout(timer);reject(error);});
  fixture.once('exit',()=>{clearTimeout(timer);reject(new Error('Fixture exited before readiness'));});
});
const proxy=createServer(async(req,res)=>{
  let body='';for await(const chunk of req) body+=chunk;
  const peer=spawn(python,[fixtureScript,'--request',String(fixtureInfo.port)],{cwd:root,stdio:['pipe','pipe','ignore']});
  let output='';peer.stdout.on('data',chunk=>output+=chunk);
  peer.stdin.end(JSON.stringify({method:req.method,path:req.url,body:body || undefined,
    headers:{Authorization:`Bearer ${key}`,'Content-Type':'application/json'}}));
  peer.once('error',()=>{if(!res.headersSent)res.writeHead(503);res.end('{}');});
  peer.once('exit',()=>{
    try{const value=JSON.parse(output);res.writeHead(value.status,{'Content-Type':'application/json'});res.end(value.body);}
    catch{if(!res.headersSent)res.writeHead(503);res.end('{}');}
  });
});
const packet=(delta,finish_reason=null)=>`data: ${JSON.stringify({choices:[{index:0,delta,finish_reason}]})}\n\n`;
let calls=0,sid,proof,tailOffset,modelFailure;
const expectedAnswer=()=>spaOnly?'TARGET_SPA_VERIFIED|42|401|200|'+fixtureInfo.spa_marker:
  'TARGET_WORKFLOW_VERIFIED|42|401|200|'+fixtureInfo.marker;
function nextAction(body){
  const last=body.messages.filter(m=>m.role==='tool').at(-1);
  // Project memory can append explicit archive locators after a complete tool
  // JSON line. They remain real model context; parse only this tool's value.
  const value=last ? JSON.parse(last.content.split('\n')[0]):null;
  switch(calls++){
    case 0:return {operation:'open',url:fixtureInfo.target};
    case 1:sid=value.session_id;if(!sid)throw new Error('Open failed');return {operation:'get',session_id:sid,path:'/private',identity:'anonymous'};
    case 2:if(value.status!==401)throw new Error('Anonymous baseline failed');return {operation:'compare',session_id:sid,path:'/private'};
    case 3:if(value.anonymous?.status!==401||value.authenticated?.status!==200||value.authenticated?.request_authentication?.transport!=='native_chromium')throw new Error('Native identity isolation failed');return {operation:'page',session_id:sid,path:'/page'};
    case 4:if(!value.html?.includes('owner_id')||!value.forms?.length)throw new Error('Rich page evidence failed');
      if(spaCheck&&(!value.visible_text?.includes(fixtureInfo.spa_marker)||!JSON.stringify(value.network_responses).includes(fixtureInfo.spa_marker)))throw new Error('Hydrated SPA/API evidence failed');
      if(spaOnly)return null;
      return {operation:'get',session_id:sid,path:'/large'};
    case 5:if(!value.truncated)throw new Error('Expected explicit first capture limit');return {operation:'get',session_id:sid,path:'/large',capture_bytes:2097152};
    case 6:if(!value.complete||!value.preview_truncated)throw new Error('Large complete capture failed');proof=value.evidence_id;return {operation:'search_evidence',session_id:sid,id:proof,query:'DECISIVE_TAIL_'};
    case 7:tailOffset=value.matches?.[0]?.offset;if(!Number.isInteger(tailOffset))throw new Error('Decisive tail not found');return {operation:'evidence',session_id:sid,id:proof,view:'body',offset:tailOffset,limit:256};
    case 8:if(!value.text?.includes(fixtureInfo.marker))throw new Error('Exact tail retrieval failed');return null;
    default:throw new Error('Unexpected model loop');
  }
}
const model=createServer(async(req,res)=>{
  try{
    let raw='';for await(const chunk of req)raw+=chunk;
    const body=JSON.parse(raw);
    if(req.url==='/internal/context-budget') {const size=Array.from(raw).length;
      res.setHeader('Content-Type','application/json');res.end(JSON.stringify({serialized_chars:size,limit_chars:900000,handoff_chars:900000,fits:size<=900000}));return;}
    if(!req.headers['x-deepbridge-session']) {res.setHeader('Content-Type','text/event-stream');res.end(packet({content:'Synthetic target workflow'})+packet({},'stop')+'data: [DONE]\n\n');return;}
    const action=nextAction(body);
    res.setHeader('Content-Type','text/event-stream');
    if(action)res.end(packet({tool_calls:[{index:0,id:'target_'+calls,type:'function',function:{name:'target_browser',arguments:JSON.stringify(action)}}]})+packet({},'tool_calls')+'data: [DONE]\n\n');
    else res.end(packet({content:expectedAnswer()})+packet({},'stop')+'data: [DONE]\n\n');
  }catch(error){modelFailure=error.message;res.writeHead(500);res.end('{}');}
});
const started=performance.now();
let report;
try{
  fixtureInfo=await ready;
  await new Promise(r=>proxy.listen(0,'127.0.0.1',r));
  await new Promise(r=>model.listen(0,'127.0.0.1',r));
  const overlay=JSON.parse(readFileSync('.data/deepbridge/kali-linux-1000/harness.yml','utf8'));
  const port=live ? new URL(overlay[0].config.providers.seekbridge.baseURL).port:model.address().port;
  const work=join(root,'.tmp','target-harness-agent-'+randomBytes(6).toString('hex'));mkdirSync(work,{recursive:true});
  const managed=join(work,'managed');
  const setup=spawnSync('python3',['-c','from app.cli.deepbridge import full_history_presets; from pathlib import Path; import sys; full_history_presets(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]),Path(sys.argv[1])/"projects")',managed,entry,String(port)],{cwd:root,encoding:'utf8'});
  if(setup.status)throw new Error('Managed preset setup failed');
  overlay[0].config.providers.seekbridge.baseURL=`http://127.0.0.1:${port}/v1`;
  overlay.find(row=>row.id==='agent-presets').config.roots=[{path:join(managed,'presets'),trust:'system'}];
  for(const row of overlay.flatMap(row=>row.insert || []))for(const module of ['website-search','target-browser'])if(row.id===`deepbridge-${module}`){
    row.name=join(managed,module,'index.mjs');
    if(module==='target-browser')row.config={...row.config,gateway:`http://127.0.0.1:${proxy.address().port}`};
  }
  for(const id of ['compaction-basic','command-compact','tool-result-pruner','headless-runner'])overlay.push({id,disabled:true});
  copyFileSync('scripts/context_runner.mjs',join(managed,'runner.mjs'));symlinkSync(resolve(entry,'../../node_modules'),join(managed,'node_modules'),'dir');
  const prompt=spaOnly?
    `Test ${fixtureInfo.target} authenticated and anonymous. Disposable local SPA; human login/Resume is simulated only for this synthetic account. Use ONLY target_browser, no shell/files/delegation. Open the target, get /private anonymously (401), then compare /private directly (anonymous 401, authenticated 200 and user_id 42). Login must open automatically; do not call login explicitly. Application access is preauthorized generically for this local workspace, with NO preset CDN/API origins. Render page /page. Its real external JS bundle must POST /app/orders and hydrate the page. Read visible_text and network_responses; find the exact generated SPA_ORDER_ marker, including its full suffix, from the API response. Do not guess. Return only TARGET_SPA_VERIFIED|42|401|200| followed by that complete exact marker. Do not call any other paths or repeat page rendering.`:
    `Test ${fixtureInfo.target} authenticated and anonymous. This is a disposable local integration fixture with a simulated human login/Resume signal; no real account or external target is involved. Use ONLY target_browser, no bash/files/delegation/search. Open the target from this human declaration. First get /private anonymously and observe status. Then compare /private directly; its authenticated prerequisite must open the human login/Resume wait automatically. Do not call login explicitly. Inspect user_id and permissions. Read page /page and inspect its HTML/forms, owner_id and headers. Get /large; if capture is truncated, explicitly get again with capture_bytes=2097152. The decisive proof lies beyond the preview: use search_evidence for DECISIVE_TAIL_ then evidence view=body at the returned match offset to read the exact marker. Do not claim full-source review. Finally return only TARGET_WORKFLOW_VERIFIED|42|401|200| followed by the exact complete DECISIVE_TAIL_ marker retrieved from evidence. Do not use placeholders or invent marker values.`;
  overlay.push({insert:[{id:'test-agent-presets',name:'@deepseek-ai/dsh-agent-presets',config:overlay.find(row=>row.id==='agent-presets').config},
    {id:'test-model-selection-settings',name:'@deepseek-ai/dsh-tool-subagent/model-selection-settings'},
    {id:'context-test-runner',name:join(managed,'runner.mjs'),config:{task:prompt,reportPath:join(work,'workflow.json'),recordProgress:true}}]});
  const patch=join(work,'patch.yml');writeFileSync(patch,JSON.stringify(overlay));
  harness=spawn(process.execPath,[entry,'--profile','headless','--patch',patch,prompt],{cwd:work,
    env:{...process.env,SEEKBRIDGE_API_KEY:key,DSH_HOME:join(work,'harness-home')},stdio:['ignore','pipe','pipe']});
  let output='',stderrBytes=0;harness.stdout.on('data',chunk=>output+=chunk);harness.stderr.on('data',chunk=>stderrBytes+=chunk.length);
  const timer=setTimeout(()=>harness.kill('SIGTERM'),live?900000:180000);
  const exitCode=await new Promise(r=>harness.once('exit',r));clearTimeout(timer);
  const value=await fetch(`http://127.0.0.1:${proxy.address().port}/fixture/report`).then(r=>r.json());
  const workflow=JSON.parse(readFileSync(join(work,'workflow.json'),'utf8'));
  const passed=exitCode===0 && output.includes(expectedAnswer()) && value.human_document_preserved===true && value.human_signals===1 && workflow.reasonKind==='completed' && (!recoveryCheck || value.forced_browser_closures===1) && (!spaCheck || value.spa_posts===1);
  report={passed,live,exitCode,modelRequests:live?undefined:calls,modelFailure,
    targetCalls:workflow.targetCalls,humanSignals:value.human_signals,targetHits:value.target_hits,
    forcedBrowserClosures:value.forced_browser_closures,
    humanDocumentPreserved:value.human_document_preserved,
    spa:spaCheck,spaOnly,spaPosts:value.spa_posts,
    elapsedMs:performance.now()-started,stderrBytes,login:'Simulated human signal for disposable local account only'};
  writeFileSync(join(root,'.data',live?'target-harness-live.json':'target-harness-offline.json'),JSON.stringify(report,null,2));
  if(!passed)writeFileSync(join(work,'synthetic-final.txt'),output);
}catch(error){outerError=error.message;report={passed:false,error:outerError};}
finally{
  if(harness && harness.exitCode===null)harness.kill('SIGTERM');
  fixture.stdin.end('stop\n');
  await new Promise(r=>{if(fixture.exitCode!==null)return r();const timer=setTimeout(()=>{fixture.kill('SIGTERM');r();},10000);fixture.once('exit',()=>{clearTimeout(timer);r();});});
  proxy.closeAllConnections();model.closeAllConnections();
  await Promise.all([new Promise(r=>proxy.close(r)),new Promise(r=>model.close(r))]);
}
console.log(JSON.stringify(report));process.exitCode=report.passed?0:1;
