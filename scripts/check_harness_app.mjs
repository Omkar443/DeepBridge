// Opt-in live completion check. Builds only a disposable synthetic app.
import {readFileSync, writeFileSync, mkdirSync, copyFileSync, symlinkSync, existsSync} from 'node:fs';
import {spawn, spawnSync} from 'node:child_process';
import {resolve, join} from 'node:path';
import {randomBytes} from 'node:crypto';

const root = resolve('.');
const entry = process.env.SEEKBRIDGE_DSH_ENTRY;
if (!entry) throw new Error('Set SEEKBRIDGE_DSH_ENTRY');
const overlay = JSON.parse(readFileSync('.data/deepbridge/kali-linux-1000/harness.yml', 'utf8'));
const provider = overlay[0].config.providers.seekbridge;
const key = readFileSync('.data/seekbridge-api-key', 'utf8').trim();
const work = join(root, '.tmp', 'app-build-' + randomBytes(6).toString('hex'));
mkdirSync(work, {recursive:true});
const managed = join(work, 'managed');
const setup = spawnSync('python3', ['-c',
  'from app.cli.deepbridge import full_history_presets; from pathlib import Path; import sys; full_history_presets(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[1])/"projects")',
  managed, entry, String(new URL(provider.baseURL).port)], {cwd:root, encoding:'utf8'});
if (setup.status) throw new Error('Synthetic preset setup failed');
overlay.find(row => row.id === 'agent-presets').config.roots = [{path:join(managed,'presets'),trust:'system'}];
for (const row of overlay.flatMap(row => row.insert || []))
  if (row.id === 'deepbridge-website-search') row.name=join(managed,'website-search/index.mjs');
for (const id of ['compaction-basic','command-compact','tool-result-pruner','headless-runner']) overlay.push({id,disabled:true});
copyFileSync(join(root,'scripts/context_runner.mjs'),join(managed,'runner.mjs'));
symlinkSync(resolve(entry,'../../node_modules'),join(managed,'node_modules'),'dir');
const prompt = `Build and complete a polished responsive offline task-list app in this disposable workspace.
Use exactly index.html, app.css and app.js, plain browser JavaScript, no dependencies or network assets.
Implement adding, completing and deleting tasks, persistent localStorage state, empty-state UI,
safe text rendering of user task strings, and graceful recovery from malformed saved state.
Use a labelled textbox named Task, a button named Add task, one checkbox per task,
and a button named Delete task per task. Ensure no horizontal overflow at a 375px viewport.
Make coherent changes rather than one request per trivial step. Work only in this directory.
Create the complete app, run node --check app.js, inspect the final files, fix actual errors,
then give a concise final conclusion including APP_READY. Do not delegate, perform web searches,
install packages or start a persistent server. Do not claim tests you did not run.`;
overlay.push({insert:[
  {id:'test-agent-presets',name:'@deepseek-ai/dsh-agent-presets',config:overlay.find(row=>row.id==='agent-presets').config},
  {id:'test-model-selection-settings',name:'@deepseek-ai/dsh-tool-subagent/model-selection-settings'},
  {id:'context-test-runner',name:join(managed,'runner.mjs'),config:{task:prompt,reportPath:join(work,'workflow.json'),recordProgress:true}},
]});
const patch=join(work,'patch.yml'); writeFileSync(patch,JSON.stringify(overlay));
const started=performance.now();
const child=spawn(process.execPath,[entry,'--profile','headless','--patch',patch,prompt],{
  cwd:work,env:{...process.env,SEEKBRIDGE_API_KEY:key,DSH_HOME:join(work,'harness-home')},stdio:['ignore','pipe','pipe']});
let stdout='', stderrBytes=0, overflow=false;
child.stdout.on('data',data=>{stdout+=data.toString();if(stdout.length>200000){overflow=true;child.kill('SIGTERM');}});
child.stderr.on('data',data=>{stderrBytes+=data.length;});
const timer=setTimeout(()=>child.kill('SIGTERM'),360000);
const exitCode=await new Promise(done=>{child.once('exit',done);child.once('error',()=>done(-1));});
clearTimeout(timer);
const files=['index.html','app.css','app.js'].every(name=>existsSync(join(work,name)));
const syntax=files?spawnSync(process.execPath,['--check',join(work,'app.js')],{encoding:'utf8'}):null;
let workflow=null;try{workflow=JSON.parse(readFileSync(join(work,'workflow.json'),'utf8'));}catch{}
const report={passed:exitCode===0&&!overflow&&files&&syntax?.status===0&&stdout.includes('APP_READY'),
  exitCode,files,syntaxPassed:syntax?.status===0,progressNotes:workflow?.progressNotes?.length??0,
  maximumParallelCalls:workflow?.maximumParallelCalls??0,stderrBytes,elapsedMs:performance.now()-started,
  work};
writeFileSync(join(work,'result.json'),JSON.stringify(report,null,2));
if(!report.passed)writeFileSync(join(work,'synthetic-final.txt'),stdout);
console.log(JSON.stringify(report));process.exitCode=report.passed?0:1;
