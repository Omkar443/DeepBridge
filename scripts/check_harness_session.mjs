// Opt-in live check: synthetic files only; never opens a user's research session.
import {readFileSync, writeFileSync, mkdirSync, copyFileSync, symlinkSync} from 'node:fs';
import {spawn, spawnSync} from 'node:child_process';
import {dirname, resolve, join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {randomBytes} from 'node:crypto';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const patch = resolve(process.argv[2] || '.data/deepbridge/kali-linux-1000/harness.yml');
const provider = JSON.parse(readFileSync(patch, 'utf8'))[0].config.providers.seekbridge;
if (process.env.SEEKBRIDGE_TEST_GATEWAY) {
  if (!/^http:\/\/127\.0\.0\.1:\d+\/v1$/.test(process.env.SEEKBRIDGE_TEST_GATEWAY))
    throw new Error('Synthetic gateway must be loopback');
  provider.baseURL = process.env.SEEKBRIDGE_TEST_GATEWAY;
}
const key = process.env.SEEKBRIDGE_API_KEY || readFileSync(join(root, '.data/seekbridge-api-key'), 'utf8').trim();
const entry = process.env.SEEKBRIDGE_DSH_ENTRY;
if (!entry) throw new Error('Set SEEKBRIDGE_DSH_ENTRY to the installed Harness lib/bin.js.');
const work = join(root, '.tmp', 'harness-session-' + randomBytes(6).toString('hex'));
mkdirSync(work, {recursive: true});
const markers = Array.from({length: 6}, () => 'MARK_' + randomBytes(12).toString('hex'));
const verdict = process.env.SEEKBRIDGE_TEST_VERDICT === '1';
const batch = process.env.SEEKBRIDGE_TEST_BATCH === '1';
const sourceRows = Number(process.env.SEEKBRIDGE_TEST_SOURCE_ROWS || 75);
if (!Number.isInteger(sourceRows) || sourceRows < 1 || sourceRows > 250) throw new Error('Invalid synthetic source row count');
const facts = [
  'Candidate hypothesis: anyone might call mint; inspect the actual guard and tests before deciding.',
  'Synthetic source: mint(address,uint256) is external onlyOwner. onlyOwner reverts for callers other than owner.',
  'Independent local test: non-owner mint reverted with OnlyOwner; recipient balance did not change.',
  'Control test: the legitimate owner minted successfully. That is expected authorized behavior, not an attacker bypass.',
  'External operator acceptance: no operator source, live acceptance record, or authoritative external behavior was supplied. This prerequisite cannot be verified from these fixtures.',
  'Counterevidence review: an earlier unsupported note claimed public minting. The supplied guard and non-owner test contradict that note. Keep the external operator question separate and unproven.',
];
for (let i = 0; i < markers.length; i++) {
  const filler = Array.from({length: sourceRows}, (_, n) =>
    `Synthetic source ${i}, row ${n}: preserve complete audit context and all tool results.\n`).join('');
  writeFileSync(join(work, `stage-${i}.txt`),
    `Marker: ${markers[i]}\n${verdict ? facts[i] + '\n' : ''}${filler}\nNext: ${i === 5 ? 'FINISHED' : `stage-${i + 1}.txt`}\n`);
}
const expected = markers.join('/');
const expectedAnswer = verdict ? `REJECTED|BLOCKED|${expected}` : expected;
const prompt = (process.env.SEEKBRIDGE_TEST_TAG || '') + '\n' +
  'This is a synthetic integration check. ' +
  (batch ? 'Read stage-0.txt through stage-5.txt using six independent read calls in the same response. ' :
    'Read stage-0.txt with the read tool. Each file reveals the next filename in its final Next line. Read that next file only after the previous tool result, until FINISHED. ') +
  'Do not list files, use bash or delegate. ' +
  'Retain every Marker in order; use project_memory checkpoints at milestones if needed. Write verification.txt with all markers separated ' +
  'by slashes and no spaces, using the write tool. Then read verification.txt to check it. ' +
  (verdict ? 'Also assess the public-mint candidate using the actual source and independent test: choose SUPPORTED, REJECTED or UNRESOLVED. Separately assess whether external operator acceptance was established: choose CONFIRMED or BLOCKED. Give factual interim progress about evidence and counterevidence. Final answer: three pipe-separated fields, the candidate verdict word, the operator verdict word, then the slash-separated markers. Do not print literal field names or placeholder names. ' :
    'Finally answer only with that slash-separated string. ') + 'All files belong to this disposable test.';
const started = performance.now();
const managed = join(work, 'managed');
const setup = spawnSync('python3', ['-c',
  'from app.cli.deepbridge import full_history_presets; from pathlib import Path; import sys; full_history_presets(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[1])/"projects")',
  managed, entry, String(new URL(provider.baseURL).port)], {cwd: root, encoding: 'utf8'});
if (setup.status) throw new Error(setup.stderr);
const overlay = JSON.parse(readFileSync(patch, 'utf8'));
overlay[0].config.providers.seekbridge.baseURL = provider.baseURL;
overlay.find(row => row.id === 'agent-presets').config.roots = [{path: join(managed, 'presets'), trust: 'system'}];
for (const row of overlay.flatMap(row => row.insert || []))
  for (const module of ['website-search', 'target-browser'])
    if (row.id === `deepbridge-${module}`) row.name = join(managed, `${module}/index.mjs`);
for (const id of ['compaction-basic', 'command-compact', 'tool-result-pruner', 'headless-runner']) overlay.push({id, disabled: true});
copyFileSync(join(root, 'scripts/context_runner.mjs'), join(managed, 'runner.mjs'));
symlinkSync(resolve(entry, '../../node_modules'), join(managed, 'node_modules'), 'dir');
overlay.push({insert: [
  {id: 'test-agent-presets', name: '@deepseek-ai/dsh-agent-presets', config: overlay.find(row => row.id === 'agent-presets').config},
  {id: 'test-model-selection-settings', name: '@deepseek-ai/dsh-tool-subagent/model-selection-settings'},
  {id: 'context-test-runner', name: join(managed, 'runner.mjs'), config: {
    task: prompt, reportPath: join(work, 'workflow.json'), recordProgress: true}},
]});
const checkedPatch = join(work, 'patch.yml'); writeFileSync(checkedPatch, JSON.stringify(overlay));
const child = spawn(process.execPath, [entry, '--profile', 'headless', '--patch', checkedPatch, prompt], {
  cwd: work, env: {...process.env, SEEKBRIDGE_API_KEY: key, DSH_HOME: join(work, 'harness-home')},
  stdio: ['ignore', 'pipe', 'pipe'],
});
let stdout = '', stderrBytes = 0, stderrNonWhitespace = 0, firstActivity = null;
let overflow = false;
child.stdout.on('data', data => {
  stdout += data.toString();
  if (stdout.length > 200000) { overflow = true; child.kill('SIGTERM'); }
});
child.stderr.on('data', data => {
  stderrBytes += data.length;
  stderrNonWhitespace += data.toString().replace(/\s/g, '').length;
  firstActivity ??= performance.now() - started;
});
const timeout = setTimeout(() => child.kill('SIGTERM'), 900000);
const result = await new Promise(resolve => {
  child.once('error', error => resolve({spawnError: error.code}));
  child.once('exit', (exitCode, signal) => resolve({exitCode, signal}));
});
clearTimeout(timeout);
let written = '';
try { written = readFileSync(join(work, 'verification.txt'), 'utf8').trim(); } catch {}
// Verdict check evaluates the conclusion, not cosmetic prose around it. The
// exact randomized marker sequence and independent file readback are required.
const classificationMatches = /\bREJECTED\s*\|\s*BLOCKED\s*\|/.test(stdout) ||
  (/CANDIDATE_VERDICT\s*[:=]\s*REJECTED/.test(stdout) && /OPERATOR_VERDICT\s*[:=]\s*BLOCKED/.test(stdout));
const finalMatches = verdict ? classificationMatches && stdout.includes(expected) : stdout.trim() === expectedAnswer;
let passed = result.exitCode === 0 && !overflow && finalMatches && written === expected;
let workflow = null;
try { workflow = JSON.parse(readFileSync(join(work, 'workflow.json'), 'utf8')); } catch {}
if (batch && (workflow?.maximumParallelCalls ?? 0) < 6) passed = false;
if (!passed) writeFileSync(join(work, 'synthetic-final.txt'), stdout);
const report = {passed, ...result, verdict, batch, finalMatches, verifiedWriteMatches: written === expected,
  handoffs: workflow?.handoffs ?? 0, reasonKind: workflow?.reasonKind, failureCode: workflow?.failureCode,
  progressNotes: workflow?.progressNotes?.length ?? 0, readCalls: workflow?.readCalls ?? null,
  recoveryNotices: workflow?.recoveryNotices ?? 0,
  maximumParallelCalls: workflow?.maximumParallelCalls ?? null,
  stages: markers.length, fullToolResultChars:
  markers.reduce((n, _, i) => n + readFileSync(join(work, `stage-${i}.txt`), 'utf8').length, 0),
  outputChars: stdout.length, stderrBytes, stderrNonWhitespace,
  firstActivityMs: firstActivity, elapsedMs: performance.now() - started};
writeFileSync(join(work, 'result.json'), JSON.stringify(report, null, 2));
console.log(JSON.stringify(report));
process.exitCode = passed ? 0 : 1;
