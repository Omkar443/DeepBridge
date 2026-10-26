// Opt-in live test: public documentation query, isolated Harness session/archive.
import {readFileSync, writeFileSync, mkdirSync, copyFileSync, symlinkSync, mkdtempSync} from 'node:fs';
import {spawn, spawnSync} from 'node:child_process';
import {dirname, resolve, join} from 'node:path';
import {fileURLToPath} from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const entry = process.env.SEEKBRIDGE_DSH_ENTRY;
if (!entry) throw new Error('Set SEEKBRIDGE_DSH_ENTRY to installed Harness lib/bin.js');
const patch = resolve(process.argv[2] || '.data/deepbridge/kali-linux-1000/harness.yml');
const overlay = JSON.parse(readFileSync(patch, 'utf8'));
const provider = overlay[0].config.providers.seekbridge;
if (process.env.SEEKBRIDGE_TEST_GATEWAY) {
  if (!/^http:\/\/127\.0\.0\.1:\d+\/v1$/.test(process.env.SEEKBRIDGE_TEST_GATEWAY))
    throw new Error('Synthetic gateway must be loopback');
  provider.baseURL=process.env.SEEKBRIDGE_TEST_GATEWAY;
}
const key = process.env.SEEKBRIDGE_API_KEY || readFileSync(join(root, '.data/seekbridge-api-key'), 'utf8').trim();
mkdirSync(join(root, '.tmp'), {recursive: true});
const work = mkdtempSync(join(root, '.tmp/harness-search-'));
const managed = join(work, 'managed');
const setup = spawnSync('python3', ['-c',
  'from app.cli.deepbridge import full_history_presets; from pathlib import Path; import sys; full_history_presets(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[1])/"projects")',
  managed, entry, String(new URL(provider.baseURL).port)], {cwd: root, encoding: 'utf8'});
if (setup.status) throw new Error(setup.stderr);
overlay.find(row => row.id === 'agent-presets').config.roots = [{path: join(managed, 'presets'), trust: 'system'}];
for (const row of overlay.flatMap(row => row.insert || []))
  if (row.id === 'deepbridge-website-search') {
    row.name = join(managed, 'website-search/index.mjs');
    row.config={...row.config,gateway:new URL(provider.baseURL).origin};
  }
for (const id of ['compaction-basic', 'command-compact', 'tool-result-pruner', 'headless-runner'])
  overlay.push({id, disabled: true});
copyFileSync(join(root, 'scripts/context_runner.mjs'), join(managed, 'runner.mjs'));
symlinkSync(resolve(entry, '../../node_modules'), join(managed, 'node_modules'), 'dir');
const reportPath = join(work, 'events-report.json');
const progress = process.env.SEEKBRIDGE_TEST_PROGRESS === '1';
const reuse = process.env.SEEKBRIDGE_TEST_SEARCH_REUSE === '1';
if (progress) {
  writeFileSync(join(work, 'probe-a.txt'), 'Synthetic fixture: only the owner can write this resource. Unauthorized callers are denied. The independent check is in probe-b.txt.\n');
  writeFileSync(join(work, 'probe-b.txt'), 'Synthetic counterevidence: the local unauthorized-caller test was denied, matching the owner guard. Public-write finding is unsupported by these fixtures.\n');
}
const task = progress ? 'Review probe-a.txt, then independently read probe-b.txt using the read tool, ' +
  'to decide whether the proposed public-write finding is supported by these synthetic fixtures. ' +
  'Do not use shell, web search, delegation or file writes. Finally answer only CHECK_DONE.' :
  'This is a public documentation integration check. Call web_search exactly once, ' +
  'with queries ["Python 3 csv module official documentation docs.python.org"]. ' +
  'Do not fetch, execute shell commands, read or write files or delegate. After a successful ' +
  'search result containing the official Python CSV documentation source, answer only SEARCH_OK. ' +
  'If the tool fails or lacks that source, answer SEARCH_FAILED. No other work is requested.';
const searchTask=reuse ? 'Synthetic search integration check: use web_search for fixture-first, then fixture-second in separate tool calls. No other tools. Answer only SEARCH_OK.' : task;
overlay.push({insert: [
  {id: 'test-agent-presets', name: '@deepseek-ai/dsh-agent-presets', config: overlay.find(row => row.id === 'agent-presets').config},
  {id: 'test-model-selection-settings', name: '@deepseek-ai/dsh-tool-subagent/model-selection-settings'},
  {id: 'context-test-runner', name: join(managed, 'runner.mjs'), config: {task:searchTask, reportPath, recordProgress: progress}},
]});
const checkedPatch = join(work, 'patch.yml');
writeFileSync(checkedPatch, JSON.stringify(overlay));
const started = performance.now();
const child = spawn(process.execPath, [entry, '--profile', 'headless', '--patch', checkedPatch, task], {
  cwd: work, env: {...process.env, SEEKBRIDGE_API_KEY: key, DSH_HOME: join(work, 'harness-home')},
  stdio: ['ignore', 'pipe', 'pipe'],
});
let stdout = '', stderrBytes = 0;
child.stdout.on('data', data => { stdout += data.toString(); });
child.stderr.on('data', data => { stderrBytes += data.length; });
const timeout = setTimeout(() => child.kill('SIGTERM'), 900000);
const result = await new Promise(resolve => {
  child.once('error', error => resolve({spawnError: error.code}));
  child.once('exit', (exitCode, signal) => resolve({exitCode, signal}));
});
clearTimeout(timeout);
let events = {}; try { events = JSON.parse(readFileSync(reportPath, 'utf8')); } catch {}
const passed = result.exitCode === 0 && events.completed && (progress ?
  stdout.trim() === 'CHECK_DONE' && events.readCalls === 2 && events.progressNotes?.length >= 1 :
  stdout.trim() === 'SEARCH_OK' && events.searchCalls === (reuse ? 2 : 1) && events.results?.some(r => r.pythonSourcePresent));
const report = {passed: !!passed, ...result, ...events, outputChars: stdout.length,
  stderrBytes, elapsedMs: performance.now() - started};
writeFileSync(join(work, 'result.json'), JSON.stringify(report, null, 2));
console.log(JSON.stringify(report));
process.exitCode = passed ? 0 : 1;
