// Installed Harness tool -> website search provider identity check, fully offline.
import {createServer} from 'node:http';
import {spawn} from 'node:child_process';
const packet=(delta,finish_reason=null)=>`data: ${JSON.stringify({choices:[{index:0,delta,finish_reason}]})}\n\n`;
let calls=0, searches=[], failure;
const server=createServer(async(req,res)=>{
  try {
    let raw='';for await(const part of req) raw+=part;
    const body=JSON.parse(raw || '{}');
    if(req.url==='/internal/context-budget') {
      res.setHeader('Content-Type','application/json');
      res.end(JSON.stringify({serialized_chars:raw.length,limit_chars:900000,handoff_chars:900000,fits:true}));return;
    }
    if(req.url==='/internal/web-search') {
      searches.push({owner:req.headers['x-deepbridge-session'],query:body.query});
      res.setHeader('Content-Type','application/json');
      res.end(JSON.stringify({provider:'deepbridge-website',truncated:false,content:'Synthetic local search result.',sources:[
        {url:'https://docs.python.org/3/library/csv.html',title:'Synthetic citation fixture'}]}));return;
    }
    if(req.url!=='/v1/chat/completions') {res.writeHead(404);res.end();return;}
    res.setHeader('Content-Type','text/event-stream');
    if(!req.headers['x-deepbridge-session']) {
      res.end(packet({content:'Synthetic search check'})+packet({},'stop')+'data: [DONE]\n\n');return;
    }
    calls++;
    if(calls<=2) res.end(packet({tool_calls:[{index:0,id:'search_'+calls,type:'function',function:{
      name:'web_search',arguments:JSON.stringify({queries:[calls===1?'fixture-first':'fixture-second']})}}]})+
      packet({},'tool_calls')+'data: [DONE]\n\n');
    else res.end(packet({content:'SEARCH_OK'})+packet({},'stop')+'data: [DONE]\n\n');
  } catch(error) {failure=error.message;res.writeHead(500);res.end('{}');}
});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
const runs=[];
try {
  for(let run=0;run<2;run++) {
    calls=0;searches=[];
    const child=spawn(process.execPath,['scripts/check_harness_search.mjs'],{cwd:process.cwd(),
      env:{...process.env,SEEKBRIDGE_TEST_GATEWAY:`http://127.0.0.1:${server.address().port}/v1`,
        SEEKBRIDGE_TEST_SEARCH_REUSE:'1'},stdio:['ignore','pipe','pipe']});
    let out='',errorBytes=0;child.stdout.on('data',part=>out+=part);
    child.stderr.on('data',part=>errorBytes+=part.length);
    const timer=setTimeout(()=>child.kill('SIGTERM'),90000);
    const code=await new Promise(resolve=>child.once('exit',resolve));clearTimeout(timer);
    let report;try {report=JSON.parse(out.trim().split('\n').at(-1));}catch{}
    const passed=code===0 && report?.passed && searches.length===2 &&
      /^[a-f0-9]{64}$/.test(searches[0].owner || '') && searches[0].owner===searches[1].owner &&
      searches[0].query==='fixture-first' && searches[1].query==='fixture-second';
    runs.push({passed,owner:searches[0]?.owner,ownersPresent:searches.map(row=>!!row.owner),sameOwner:searches[0]?.owner===searches[1]?.owner,queriesMatch:searches[0]?.query==='fixture-first' && searches[1]?.query==='fixture-second',workflowPassed:report?.passed,searchCalls:report?.searchCalls,exitCode:code,searches:searches.length,modelRequests:calls,errorBytes});
    if(!passed) break;
  }
} finally {await new Promise(resolve=>server.close(resolve));}
const isolated=runs.length===2 && runs[0].owner!==runs[1].owner;
const passed=isolated && runs.every(run=>run.passed) && !failure;
console.log(JSON.stringify({passed,isolated,runs:runs.map(({owner,...run})=>run),failure}));
process.exitCode=passed?0:1;
