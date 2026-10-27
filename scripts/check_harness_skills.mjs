// Offline integration: actual installed Harness + native skill/read tools.
// Only model responses are synthetic; no real target or website is contacted.
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {spawn, spawnSync} from 'node:child_process';
import {readFileSync, writeFileSync, mkdirSync, copyFileSync, symlinkSync,
  mkdtempSync, rmSync} from 'node:fs';
import {dirname, resolve, join, sep} from 'node:path';
import {fileURLToPath} from 'node:url';

const root=resolve(dirname(fileURLToPath(import.meta.url)),'..');
const entry=process.env.SEEKBRIDGE_DSH_ENTRY;
const auditMode=process.env.SEEKBRIDGE_CHECK_WEB_AUDIT==='1';
const integrityMode=process.env.SEEKBRIDGE_CHECK_REASONING==='1';
const capacityMode=integrityMode && process.env.SEEKBRIDGE_CHECK_CAPACITY==='1';
let sawSourceTool=false,evidencePinned=false;
let auditCalls=0,sawAuditTool=false,sawAuditGuide=false;
assert.ok(entry,'Set SEEKBRIDGE_DSH_ENTRY to the installed lib/bin.js');
mkdirSync(join(root,'.tmp'),{recursive:true});
const work=mkdtempSync(join(root,'.tmp/harness-skills-'));
const managed=join(work,'managed');
let calls=0, sawCatalog=false, sawMain=false, sawTopic=false, sawReference=false,
  sawCustom=false, inputLimitExceeded=false;
const newRepoLoads=new Set();
const packet=(delta,finish_reason=null)=>'data: '+JSON.stringify({
  choices:[{index:0,delta,finish_reason}]})+'\n\n';
const server=createServer(async(req,res)=>{
  try {
    let raw='';for await(const part of req) {raw+=part;if(raw.length>2000000) throw Error('oversize');}
    const body=JSON.parse(raw || '{}');
    if(auditMode && req.url==='/internal/target-browser/workflow') {
      auditCalls++;res.writeHead(200,{'Content-Type':'application/json'});
      res.end(JSON.stringify({state:'NATIVE_WORKFLOW_READY',counts:{reviewed:1}}));return;
    }
    if(req.url==='/internal/context-budget') {
      res.writeHead(200,{'Content-Type':'application/json'});
      res.end(JSON.stringify({fits:!capacityMode,serialized_chars:raw.length,limit_chars:capacityMode?1:900000,
        handoff_chars:capacityMode?1:900000,transport_timeout_ms:930000,context_policy:'verbatim'}));return;
    }
    if(req.url!=='/v1/chat/completions') {res.writeHead(404);res.end();return;}
    if(!req.headers['x-deepbridge-session']) {
      res.writeHead(200,{'Content-Type':'text/event-stream'});
      res.end(packet({content:'Synthetic skills check'})+packet({},'stop')+'data: [DONE]\n\n');return;
    }
    const text=JSON.stringify(body.messages || []);
    sawSourceTool ||= (body.tools || []).some(t=>t.function?.name==='source_read');
    evidencePinned ||= text.includes('DeepBridge exact evidence manifest') &&
      text.includes('DECISIVE_TAIL_NO_LEAK') && text.includes('Never infer a leak from a label');
    sawAuditTool ||= (body.tools || []).some(t=>t.function?.name==='web_audit');
    sawAuditGuide ||= text.includes('The engine returns new results, progress');
    sawCatalog ||= text.includes('<available_skills>') && text.includes('web-security-audit');
    const results=(body.messages || []).filter(row=>row.role==='tool').map(row=>row.content).join('\n');
    sawMain ||= text.includes('Establish an evidence-based work queue');
    sawTopic ||= results.includes('hunt-idor: Harness guide');
    sawReference ||= results.includes('Crown Jewel Targets') && results.includes('IDOR');
    sawCustom ||= results.includes('CUSTOM_PROJECT_SKILL_731');
    for(const name of ['tob-variant-analysis','cf-source-security-audit','uc-webhook-trust'])
      if(results.includes('# '+name)) newRepoLoads.add(name);
    inputLimitExceeded ||= raw.length>150000;
    const queue=integrityMode ? [
      ['source_read',{path:'long-line.txt',offset:0,limit:1000}],
      ['source_read',{path:'long-line.txt',offset:2000,limit:1000}],
      ['project_memory',{operation:'list'}],
      ['project_memory',{operation:'manifest',revision:0,record:''}],
    ] : auditMode ? [['skill',{name:'web-audit-orchestration'}],
      ['web_audit',{command:'status',session_id:'a'.repeat(16)}]] : [
      ['skill',{name:'web-security-audit'}],
      ['skill',{name:'hunt-idor'}],
      ['read',{file_path:join(managed,'skills/hunt-idor/references/source/part-001.md')}],
      ['skill',{name:'local-export-check'}],
      ['skill',{name:'tob-variant-analysis'}],
      ['skill',{name:'cf-source-security-audit'}],
      ['skill',{name:'uc-webhook-trust'}],
    ];
    const next=queue[calls++];
    if(integrityMode && next?.[1].operation==='manifest') {
      const rows=JSON.parse((body.messages || []).filter(row=>row.role==='tool').at(-1).content);
      const cite=rows.filter(row=>row.type==='tool/result').at(-1);
      assert.ok(cite);
      next[1].record=JSON.stringify({citations:[{session:cite.session,seq: Number(cite.seq)}],
        constraints:['Never infer a leak from a label'],pending_decision:'Check negative control before the next action'});
    }
    res.writeHead(200,{'Content-Type':'text/event-stream'});
    if(next) res.end(packet({tool_calls:[{index:0,id:'skills_'+calls,type:'function',function:{
      name:next[0],arguments:JSON.stringify(next[1])}}]})+packet({},'tool_calls')+'data: [DONE]\n\n');
    else res.end(packet({content:integrityMode?'REASONING_INTEGRITY_OK':'SKILLS_INTEGRATION_OK'})+packet({},'stop')+'data: [DONE]\n\n');
  } catch(error) {res.writeHead(500);res.end(JSON.stringify({error:{code:'fixture_error'}}));}
});
let child, passed=false, report;
try {
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const port=server.address().port;
  const patch=join(work,'patch.json');
  const setup=spawnSync('python3',['-c',
    'from pathlib import Path; from app.cli.deepbridge import full_history_presets,harness_overlay,parser; import sys; d=Path(sys.argv[1]); p=full_history_presets(d,Path(sys.argv[2]),int(sys.argv[3]),d/"projects"); a=parser().parse_args(["--relay-port",sys.argv[3]]); harness_overlay(Path(sys.argv[4]),a,900,p)',
    managed,entry,String(port),patch],{cwd:root,encoding:'utf8'});
  assert.equal(setup.status,0,setup.stderr);
  const projectSkill=join(work,'.agents/skills/local-export-check');
  mkdirSync(projectSkill,{recursive:true});
  writeFileSync(join(projectSkill,'SKILL.md'),
    '---\nname: local-export-check\ndescription: Project-local web export permission fixture.\n---\nCUSTOM_PROJECT_SKILL_731');
  if(integrityMode) writeFileSync(join(work,'long-line.txt'),
    'x'.repeat(2500)+'DECISIVE_TAIL_NO_LEAK漢🙂: negative control denied access.');
  copyFileSync(join(root,'scripts/context_runner.mjs'),join(managed,'runner.mjs'));
  symlinkSync(resolve(entry,'../../node_modules'),join(managed,'node_modules'),'dir');
  const overlay=JSON.parse(readFileSync(patch,'utf8'));
  // Match the Web app's ownership: the mounted standard preset owns discovery
  // and the skill tool. A second base/headless tool would shadow that catalog.
  for(const id of ['compaction-basic','command-compact','tool-result-pruner','headless-runner',
                   'skill-filesystem','tool-skill'])
    overlay.push({id,disabled:true});
  overlay.push({insert:[
    {id:'test-agent-presets',name:'@deepseek-ai/dsh-agent-presets',
      config:overlay.find(row=>row.id==='agent-presets').config},
    {id:'test-model-selection-settings',name:'@deepseek-ai/dsh-tool-subagent/model-selection-settings'},
    {id:'context-test-runner',name:join(managed,'runner.mjs'),config:{
      task:integrityMode?'Inspect exact long-line source, retain counterevidence in a manifest and choose a supported next action. Synthetic local fixtures only.':
        'Synthetic local web-audit skill loading check. Load web-security-audit, hunt-idor, its first source part, and local-export-check. Do not contact any target or run shell commands.',
      reportPath:join(work,'events.json')}},
  ]});
  writeFileSync(patch,JSON.stringify(overlay));
  child=spawn(process.execPath,[entry,'--profile','headless','--patch',patch,'Synthetic skills check'],{
    cwd:work,env:{...process.env,SEEKBRIDGE_API_KEY:'synthetic-only',DSH_HOME:join(work,'dsh-home')},
    stdio:['ignore','pipe','pipe'],
  });
  let stdout='',stderr='';
  child.stdout.on('data',data=>stdout+=data);child.stderr.on('data',data=>stderr+=data);
  const deadline=setTimeout(()=>child.kill('SIGTERM'),90000);
  const code=await new Promise((resolve,reject)=>{child.once('error',reject);child.once('exit',resolve);});
  clearTimeout(deadline);
  const events=JSON.parse(readFileSync(join(work,'events.json'),'utf8'));
  passed=capacityMode ? calls===0 && !events.completed && events.failureCode==='CONTEXT_WINDOW_EXCEEDED' && events.handoffs===0 :
    integrityMode ? code===0 && calls===5 && events.completed && evidencePinned && sawSourceTool && events.sourceReadCalls===2 && events.handoffs===0 :
    auditMode ? code===0 && calls===3 && auditCalls===1 && sawAuditTool && sawAuditGuide && events.completed : code===0 && calls===8 && newRepoLoads.size===3 && sawCatalog && sawMain && sawTopic && sawReference && sawCustom &&
    !inputLimitExceeded && events.completed && events.readCalls===1 && stdout.includes('SKILLS_INTEGRATION_OK');
  report={passed,integrity_mode:integrityMode,capacity_mode:capacityMode,verbatim_capacity_enforced:capacityMode&&passed,
    exact_evidence_pinned:evidencePinned,native_source_tool:sawSourceTool,handoffs:events.handoffs,
    audit_mode:auditMode,audit_calls:auditCalls,native_web_audit_tool:sawAuditTool,audit_guide_loaded:sawAuditGuide,model_requests:calls,native_catalog:sawCatalog,main_loaded:sawMain,
    topic_loaded:sawTopic,exact_source_read:sawReference,project_skill_loaded:sawCustom,
    new_repository_guides_loaded:newRepoLoads.size,
    bounded_prompt:!inputLimitExceeded,website_requests:0,target_requests:0,stderr_bytes:stderr.length};
  if(!passed) writeFileSync(join(work,'diagnostic.log'),stderr);
  console.log(JSON.stringify(report));
} finally {
  if(child?.exitCode===null) child.kill('SIGTERM');
  await new Promise(resolve=>server.close(resolve));
  // Keep failed evidence for diagnosis, clean successful synthetic state.
  if(passed) {
    assert.ok(resolve(work).startsWith(resolve(root,'.tmp')+sep));
    rmSync(work,{recursive:true,force:true});
  }
}
process.exitCode=passed?0:1;
