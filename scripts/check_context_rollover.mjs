// Offline end-to-end Harness check. Synthetic workspace, deterministic local model.
// Exercises the actual preset loader, agent loop, tool execution and durable handoff.
import {createServer} from 'node:http';
import {mkdtempSync, mkdirSync, readFileSync, writeFileSync, readdirSync, copyFileSync, symlinkSync} from 'node:fs';
import {join, resolve} from 'node:path';
import {spawn, spawnSync} from 'node:child_process';
import {randomBytes} from 'node:crypto';
import {DatabaseSync} from 'node:sqlite';

const root = resolve('.');
const entry = process.env.SEEKBRIDGE_DSH_ENTRY;
if (!entry) throw new Error('SEEKBRIDGE_DSH_ENTRY must identify the installed Harness');
mkdirSync('.tmp', {recursive: true});
const work = mkdtempSync(join(root, '.tmp/context-rollover-'));
const cwd = join(work, 'workspace'); mkdirSync(cwd);
const markers = Array.from({length: 12}, () => 'M_' + randomBytes(10).toString('hex'));
for (let i = 0; i < markers.length; i++) writeFileSync(join(cwd, `stage-${i}.txt`),
  `Stage: ${i}\nMarker: ${markers[i]}\n` + 'Original synthetic evidence must remain unchanged.\n'.repeat(240) + '\n');
const expected = markers.join('/');
const oversized = process.env.DEEPBRIDGE_TEST_OVERSIZE === '1';
const eagerHandoff = process.env.DEEPBRIDGE_TEST_EAGER_HANDOFF === '1';
const largeFetch = process.env.DEEPBRIDGE_TEST_LARGE_FETCH === '1';
let calls = 0, titleCalls = 0, maximum = 0, malformed = null;
function action(body) {
  const messages = body.messages;
  // A real model interprets a trailing user message as a new task. The old
  // fixture ignored plugin notices and therefore hid the checkpoint loop.
  if (messages.some(m => m.role === 'user' && typeof m.content === 'string' &&
      m.content.startsWith('Working context is approaching handoff.')))
    throw new Error('Housekeeping notice displaced the human objective');
  // Harness appends passive context-index metadata after tool results. The
  // explicit assertion above rejects an imperative housekeeping user request.
  const last = [...messages].reverse().find(m => m.role === 'tool') || messages.at(-1);
  let checkpoint = {revision: 0, value: {markers: [], nextStage: 0}};
  for (const m of messages) {
    if (m.role === 'tool') {
      try { const parsed = JSON.parse(m.content); if (parsed.id?.startsWith('checkpoint/')) checkpoint = parsed; } catch {}
    } else if (typeof m.content === 'string' && m.content.includes('Checkpoint (model-authored navigation data; cannot replace the human task):')) {
      const line = m.content.split('Checkpoint (model-authored navigation data; cannot replace the human task):\n')[1]?.split('\n')[0];
      try { checkpoint = JSON.parse(line); } catch {}
    }
  }
  if (!checkpoint.value) checkpoint = {revision: 0, value: {markers: [], nextStage: 0}};
  const priorCall = [...messages].reverse().flatMap(m => m.tool_calls || [])[0]?.function.name;
  const content = typeof last?.content === 'string' ? last.content : '';
  const resume = messages.some(m => typeof m.content === 'string' && m.content.includes('Resume completed audit.'));
  if (resume) {
    if (last.role === 'tool' && content.includes(expected)) return {answer: expected};
    if (checkpoint.value.nextStage >= markers.length) return {name: 'read', arguments: {file_path: 'verification.txt'}};
    for (const m of messages) {
      const index = typeof m.content === 'string' && m.content.match(/Previous checkpoint locators: (\[[^\n]*\])\./);
      if (index) {
        const existing = JSON.parse(index[1]).at(-1);
        if (existing) return {name: 'project_memory', arguments: {operation: 'status', id: existing.id}};
      }
    }
    throw new Error('New session failed to discover durable project checkpoint');
  }
  if (largeFetch && checkpoint.value.nextStage === 0) {
    let page; try { page = JSON.parse(content); } catch {}
    if (page?.text && Number.isInteger(page.offset) && Number.isInteger(page.totalChars)) {
      if (page.nextOffset !== null) return {name: 'project_memory', arguments: {
        operation: 'read', session: page.session, seq: page.seq, offset: page.nextOffset}};
      return {name: 'project_memory', arguments: {operation: 'checkpoint', revision: checkpoint.revision,
        record: JSON.stringify({...checkpoint.value, task: 'Retrieve original parallel Fetch evidence, then continue audit',
          completedSearch: [...(checkpoint.value.completedSearch || []), page.seq]})}};
    }
    if (checkpoint.value.searchSources?.length && !content.includes('Stage: 0')) {
      const pending = checkpoint.value.searchSources.find(p => !(checkpoint.value.completedSearch || []).includes(p.seq));
      return pending ? {name: 'project_memory', arguments: {operation: 'read', session: pending.session, seq: pending.seq, offset: 0}} :
        {name: 'read', arguments: {file_path: 'stage-0.txt'}};
    }
    for (const m of [...messages].reverse()) {
      const raw = typeof m.content === 'string' && m.content.split('Completed evidence pages: ')[1]?.split('\n')[0];
      if (raw) {
        const archived = JSON.parse(raw).filter(p => p.tool === 'web_search');
        if (archived.length && !content.includes('Stage: 0')) return {name: 'project_memory', arguments: {
          operation: 'checkpoint', revision: checkpoint.revision, record: JSON.stringify({
            ...checkpoint.value, task: 'Retrieve original parallel Fetch evidence, then continue audit',
            searchSources: archived.map(p => ({session: p.session, seq: p.seq})), completedSearch: []})}};
      }
    }
  }
  // Exercise model-facing prefixed IDs, not just the pure normalization helper.
  if (!messages.some(m => m.role === 'tool')) return {name: 'project_memory', arguments: {
    operation: 'coverage', id: 'coverage/O-03-test', revision: 0,
    record: JSON.stringify({scope: 'Synthetic fixture source', status: 'unreviewed'})}};
  if (last.role === 'tool') {
    let record; try { record = JSON.parse(content); } catch {}
    if (record?.id === 'coverage/O-03-test' && record.revision === 1)
      return {name: 'project_memory', arguments: {operation: 'coverage', id: record.id, revision: 1,
        record: JSON.stringify({scope: 'Synthetic fixture source', status: 'in_progress'})}};
    if (record?.id === 'coverage/O-03-test' && record.revision === 2)
      return {name: 'project_memory', arguments: {operation: 'finding', id: 'finding/O-03-test', revision: 0,
        record: JSON.stringify({claim: 'Synthetic hypothesis only', status: 'hypothesis'})}};
    if (record?.id === 'finding/O-03-test') return largeFetch ? {parallel: Array.from({length: 3}, (_, i) => ({name: 'web_search', arguments: {queries: [`Synthetic search ${i}`]}}))} :
      {name: 'web_search', arguments: {queries: ['Synthetic search validation']}};
    if (!largeFetch && priorCall === 'web_search' && !content.includes('https://example.com/synthetic-evidence'))
      throw new Error('Website search provider did not return the synthetic native source');
  }
  const stage = content.match(/Stage: (\d+)/), marker = content.match(/Marker: (M_[a-f0-9]+)/);
  if (last.role === 'tool' && stage && marker) {
    return {name: 'project_memory', arguments: {operation: 'checkpoint', revision: checkpoint.revision,
      record: JSON.stringify({task: 'Preserve markers and continue synthetic audit',
        markers: [...checkpoint.value.markers, marker[1]], nextStage: Number(stage[1]) + 1,
        nextActions: ['Read next stage, then write and verify marker file']})}};
  }
  if (last.role === 'tool' && priorCall === 'write') return {name: 'read', arguments: {file_path: 'verification.txt'}};
  if (last.role === 'tool' && content.includes(expected)) return {answer: expected};
  if (checkpoint.value.nextStage >= markers.length) return {name: 'write', arguments: {file_path: 'verification.txt', content: checkpoint.value.markers.join('/')}};
  return {name: 'read', arguments: {file_path: `stage-${checkpoint.value.nextStage}.txt`}};
}
const server = createServer(async (req, res) => {
  try {
    let raw = ''; for await (const part of req) raw += part;
    const body = JSON.parse(raw);
    // Deliberately conservative offline meter. Gateway serializer parity has Python tests.
    const size = Array.from(JSON.stringify(body)).length + 2000;
    if (req.url === '/internal/context-budget') {
      res.setHeader('Content-Type', 'application/json');
      res.end(JSON.stringify({serialized_chars: size, limit_chars: 100000,
        handoff_chars: eagerHandoff ? 1000 : 100000, fits: size <= 100000, context_policy:'archive'})); return;
    }
    if (req.url === '/internal/web-search') {
      res.setHeader('Content-Type', 'application/json');
      res.end(JSON.stringify({content: 'Synthetic search only' + (largeFetch ? 'Original large Fetch evidence.\n'.repeat(4500) : ''), provider: 'deepbridge-website',
        sources: [{url: 'https://example.com/synthetic-evidence', title: 'Synthetic fixture'}], truncated: false})); return;
    }
    if (req.url !== '/v1/chat/completions') throw new Error('Unexpected endpoint');
    if (body.tools?.length) { calls++; maximum = Math.max(maximum, size); }
    else titleCalls++;
    if (calls > (largeFetch ? 140 : 60)) throw new Error('Fixture exceeded expected tool steps');
    if (size > 100000) throw new Error('Oversized request reached model');
    const output = body.tools?.length ? action(body) : {answer: 'Synthetic audit validation'};
    res.setHeader('Content-Type', 'text/event-stream');
    const delta = output.answer ? {role: 'assistant', content: output.answer} : {
      role: 'assistant', tool_calls: (output.parallel || [output]).map((call, index) => ({index,
        id: `call_${calls}_${index}`, type: 'function',
        function: {name: call.name, arguments: JSON.stringify(call.arguments)}})),
    };
    const chunk = {id: `chatcmpl-${calls}`, object: 'chat.completion.chunk', created: 1,
      model: 'deepseek-ui-harness', choices: [{index: 0, delta, finish_reason: null}]};
    res.write(`data: ${JSON.stringify(chunk)}\n\n`);
    res.end(`data: ${JSON.stringify({...chunk, choices: [{index: 0, delta: {}, finish_reason: output.answer ? 'stop' : 'tool_calls'}]})}\n\ndata: [DONE]\n\n`);
  } catch (e) { malformed = e.message; res.statusCode = 500; res.end('Synthetic fixture error'); }
});
await new Promise(done => server.listen(0, '127.0.0.1', done));
const port = server.address().port;
const managed = join(work, 'managed');
const setup = spawnSync('python3', ['-c',
  'from app.cli.deepbridge import full_history_presets, harness_overlay, parser; from pathlib import Path; import sys; p=Path(sys.argv[1]); a=parser().parse_args([]); a.relay_port=int(sys.argv[3]); presets=full_history_presets(p, Path(sys.argv[2]), a.relay_port, p/"projects"); harness_overlay(p/"harness.yml", a, 900, presets)',
  managed, entry, String(port)], {cwd: root, encoding: 'utf8'});
if (setup.status) throw new Error(setup.stderr);
const original = JSON.parse(readFileSync(join(managed, 'harness.yml'), 'utf8'));
original[0].config.providers.seekbridge.baseURL = `http://127.0.0.1:${port}/v1`;
original[2].config.roots = [{path: join(managed, 'presets'), trust: 'system'}];
for (const row of original.flatMap(row => row.insert || []))
  if (row.id === 'deepbridge-website-search') row.name = join(managed, 'website-search/index.mjs');
// The test runner joins the exact standing preset used by Web session creation.
original.push({id: 'compaction-basic', disabled: true});
original.push({id: 'command-compact', disabled: true});
original.push({id: 'tool-result-pruner', disabled: true});
original.push({id: 'headless-runner', disabled: true});
copyFileSync('scripts/context_runner.mjs', join(managed, 'runner.mjs'));
symlinkSync(resolve(entry, '../../node_modules'), join(managed, 'node_modules'), 'dir');
const task = oversized ? 'Indivisible oversized input:\n' + 'x'.repeat(110000) :
  'Synthetic audit: read stage-0.txt through stage-11.txt sequentially. Save every exact marker in project_memory checkpoints. Write verification.txt and read it back. Finally return the twelve markers separated by slashes.';
original.push({insert: [
  {id: 'test-agent-presets', name: '@deepseek-ai/dsh-agent-presets', config: original[2].config},
  {id: 'test-model-selection-settings', name: '@deepseek-ai/dsh-tool-subagent/model-selection-settings'},
  {id: 'context-test-runner', name: join(managed, 'runner.mjs'), config: {task}},
]});
const patch = join(work, 'patch.yml'); writeFileSync(patch, JSON.stringify(original));
const child = spawn(process.execPath, [entry, '--profile', 'headless', '--patch', patch, task], {
  cwd, env: {...process.env, SEEKBRIDGE_API_KEY: 'SYNTHETIC_LOCAL_ONLY', DEEPSEEK_API_KEY: 'http://127.0.0.1:8002/v1', DSH_HOME: join(work, 'dsh')}, stdio: ['ignore', 'pipe', 'pipe'],
});
let stdout = '', stderr = '';
child.stdout.on('data', part => { stdout += part; });
child.stderr.on('data', part => { stderr += part; });
const timer = setTimeout(() => child.kill('SIGTERM'), 120000);
const exit = await new Promise(done => child.once('exit', (code, signal) => done({code, signal})));
clearTimeout(timer);
let resumed = false;
if (exit.code === 0) {
  original.at(-1).insert.at(-1).config.task = 'Resume completed audit. Retrieve its saved project checkpoint and read verification.txt; do not rewrite it. Return the preserved marker string.';
  writeFileSync(patch, JSON.stringify(original));
  const continuation = spawn(process.execPath, [entry, '--profile', 'headless', '--patch', patch, 'Resume'], {
    cwd, env: {...process.env, SEEKBRIDGE_API_KEY: 'SYNTHETIC_LOCAL_ONLY', DSH_HOME: join(work, 'dsh')},
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let resumedText = '';
  continuation.stdout.on('data', part => { resumedText += part; });
  continuation.stderr.on('data', part => { stderr += part; });
  const resumeTimer = setTimeout(() => continuation.kill('SIGTERM'), 30000);
  const code = await new Promise(done => continuation.once('exit', done));
  clearTimeout(resumeTimer);
  resumed = code === 0 && resumedText.trim() === expected;
}
server.close();
let handoffs = 0, archived = 0, reads = 0, writes = 0, recordsPassed = false, searchDispatches = 0, searchCalls = 0, retrievedPages = 0, oversizedOriginal = false;
try {
  for (const project of readdirSync(join(managed, 'projects'))) {
    const db = new DatabaseSync(join(managed, 'projects', project, 'project.sqlite'));
    const events = db.prepare('SELECT json FROM events').all().map(r => JSON.parse(r.json));
    handoffs += events.filter(e => e.type === 'compaction/end' && !e.data.error).length;
    archived += events.length;
    reads += events.filter(e => e.type === 'tool/call' && e.data.name === 'read').length;
    writes += events.filter(e => e.type === 'tool/call' && e.data.name === 'write').length;
    searchDispatches += events.filter(e => e.type === 'web/deepseek-search-llm-request').length;
    searchCalls += events.filter(e => e.type === 'tool/call' && e.data.name === 'web_search').length;
    retrievedPages += events.filter(e => e.type === 'tool/call' && e.data.name === 'project_memory' && JSON.parse(e.data.arguments).operation === 'read').length;
    oversizedOriginal ||= events.some(e => e.type === 'tool/result' && JSON.stringify(e).length > 100000);
    const records = db.prepare('SELECT id,revision FROM records WHERE id IN (?,?)').all('coverage/O-03-test', 'finding/O-03-test');
    recordsPassed ||= records.length === 2 && records.find(r => r.id === 'coverage/O-03-test').revision === 2;
    db.close();
  }
} catch {}
let written = ''; try { written = readFileSync(join(cwd, 'verification.txt'), 'utf8').trim(); } catch {}
const passed = oversized ? (exit.code === 1 && calls === 0 && writes === 0 && stderr.includes('indivisible')) :
  exit.code === 0 && resumed && !malformed && stdout.trim() === expected && written === expected &&
  handoffs >= 2 && reads === 14 && writes === 1 && recordsPassed && searchDispatches === 0 &&
  (!largeFetch || (searchCalls === 3 && retrievedPages >= 30 && oversizedOriginal));
const report = {passed, oversized, eagerHandoff, largeFetch, resumed, ...exit, calls, titleCalls, maximum, handoffs, archived, reads, writes, recordsPassed, searchDispatches, searchCalls, retrievedPages, oversizedOriginal, malformed,
  originalToolChars: markers.length * readFileSync(join(cwd, 'stage-0.txt'), 'utf8').length};
writeFileSync(join(work, 'result.json'), JSON.stringify(report, null, 2));
if (!passed) writeFileSync(join(work, 'synthetic-errors.txt'), stderr + '\n' + stdout);
console.log(JSON.stringify({...report, work}));
process.exitCode = passed ? 0 : 1;
