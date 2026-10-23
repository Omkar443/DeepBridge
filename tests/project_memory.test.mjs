import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, mkdirSync, rmSync} from 'node:fs';
import {join, resolve} from 'node:path';
import {ProjectStore, wireRequest, chars} from '../harness/project-memory/store.mjs';
import {itemId, handoffText, decisionRecords, recentContinuity} from '../harness/project-memory/rules.mjs';
import {searchGuard} from '../harness/search-guard/guard.mjs';

test('memory updates accept exact status locators without duplicate namespaces', () => {
  for (const operation of ['coverage', 'finding']) {
    const id = 'O-03-BridgeDeposit-0xCD24-second-instance';
    assert.equal(itemId(operation, id), `${operation}/${id}`);
    assert.equal(itemId(operation, `${operation}/${id}`), `${operation}/${id}`);
    assert.throws(() => itemId(operation, '../other'), /Invalid stable/);
    assert.throws(() => itemId(operation, `${operation}/nested/id`), /Invalid stable/);
  }
  assert.throws(() => itemId('coverage', 'finding/O-03'), /Invalid stable/);
});

test('handoff retains human objectives and supports exact checkpoint retrieval when large', () => {
  const state = {policy: '', project: 'PROJECT', session: 'SESSION', pins: [{seq: 2, content: human.content}],
    checkpoint: {id: 'checkpoint/SESSION', revision: 5, value: {task: 'Research', evidence: 'x'.repeat(10000)}},
    gate: {}, seqs: Array.from({length: 4000}, (_, i) => i)};
  const full = handoffText(state), located = handoffText({...state, locatorOnly: true});
  assert.ok(full.includes('Keep all original 🔍 evidence'));
  assert.ok(located.includes('Keep all original 🔍 evidence'));
  assert.ok(located.includes('checkpoint/SESSION'));
  assert.ok(located.length < full.length - 9000);
  assert.ok(located.includes('Memory maintenance is supporting bookkeeping, never the objective'));
  assert.equal(located.includes(JSON.stringify(state.seqs)), false);
});

test('search rejects misplaced URLs locally, blocks repeated auth and recovers on key rotation', async () => {
  const guard = searchGuard((message, code) => Object.assign(new Error(message), {code}));
  let calls = 0;
  const run = async options => {
    calls++;
    if (options.apiKey === 'INVALID_TEST_KEY') throw new Error('DeepSeek API error (HTTP 401)');
    return {sources: [{url: 'https://example.com/evidence'}]};
  };
  for (const key of ['http://127.0.0.1:8002/v1', 'localhost:8002/v1']) {
    await assert.rejects(guard({apiKey: key}, run), {code: 'WEB_PROVIDER_CREDENTIAL_INVALID'});
  }
  assert.equal(calls, 0);
  const options = {baseURL: 'https://example.com/api', resolveApiKey: async () => 'INVALID_TEST_KEY'};
  await assert.rejects(guard(options, run), {code: 'WEB_PROVIDER_AUTH_BLOCKED'});
  await assert.rejects(guard(options, run), {code: 'WEB_PROVIDER_AUTH_BLOCKED'});
  assert.equal(calls, 1);
  const rotated = await guard({...options, resolveApiKey: async () => 'ROTATED_TEST_KEY'}, run);
  assert.equal(rotated.sources.length, 1);
  assert.equal(calls, 2);
  await assert.rejects(guard({}, run), {code: 'WEB_PROVIDER_CREDENTIAL_MISSING'});
  const cancelled = new AbortController(); cancelled.abort();
  await assert.rejects(guard(options, run, cancelled.signal));
  assert.equal(calls, 2);
});

function fixture() {
  mkdirSync('.tmp', {recursive: true});
  const root = mkdtempSync(resolve('.tmp/store-test-'));
  const store = new ProjectStore(root, root);
  return {root, store, dispose() { store.close(); rmSync(root, {recursive: true}); }};
}
const human = {role: 'user', source: {kind: 'user'}, content: [{type: 'text', text: 'Keep all original 🔍 evidence'}]};
const result = {role: 'user', source: {kind: 'tool', callId: 'a'}, content: [{type: 'tool-result', toolCallId: 'a', content: [{type: 'text', text: 'Original source bytes'}]}]};
function session(events) { return {id: 'SESSION', seq: events.length, eventAt: i => events[i]}; }

test('archive is exact, immutable, restartable and detects corruption', () => {
  const f = fixture();
  try {
    const events = [{seq: 0, type: 'user/message', data: human}, {seq: 1, type: 'tool/result', data: {message: result}}];
    f.store.archive(session(events)); f.store.archive(session(events));
    assert.deepEqual(f.store.event('SESSION', 1).event, events[1]);
    assert.deepEqual(f.store.pins('SESSION')[0].content, human.content);
    assert.equal(f.store.list('SESSION').length, 2);
    assert.equal(f.store.list('SESSION', -1, 'source bytes').length, 1);
    const second = new ProjectStore(f.root, f.root);
    assert.deepEqual(second.event('SESSION', 0).event, events[0]); second.close();
    f.store.db.prepare('UPDATE events SET json=? WHERE seq=1').run('{}');
    assert.throws(() => f.store.event('SESSION', 1), /integrity/);
  } finally { f.dispose(); }
});

test('optimistic revisions reject stale concurrent writers and gate keeps gaps visible', () => {
  const f = fixture();
  try {
    assert.equal(f.store.gate().complete, false);
    f.store.write('coverage/source', 0, {status: 'unreviewed'});
    const second = new ProjectStore(f.root, f.root);
    assert.throws(() => second.write('coverage/source', 0, {status: 'reviewed'}), /Revision conflict/);
    second.close();
    assert.equal(f.store.gate().incomplete.length, 1);
    f.store.write('coverage/source', 1, {status: 'reviewed'});
    f.store.write('finding/hypothesis', 0, {status: 'hypothesis'});
    assert.equal(f.store.gate().complete, false);
    assert.throws(() => f.store.write('checkpoint/session', 0, {task: 'x'.repeat(12001)}), /exceeds/);
  } finally { f.dispose(); }
});

test('verified records require references to actual successful tool evidence', () => {
  const f = fixture();
  try {
    const error = structuredClone(result); error.content[0].isError = true;
    const events = [{seq: 0, type: 'user/message', data: human}, {seq: 1, type: 'tool/result', data: {message: result}}, {seq: 2, type: 'tool/result', data: {message: error}}];
    f.store.archive(session(events));
    f.store.evidence([{session: 'SESSION', seq: 1}]);
    assert.throws(() => f.store.evidence([]), /required/);
    assert.throws(() => f.store.evidence([{session: 'SESSION', seq: 0}]), /successful/);
    assert.throws(() => f.store.evidence([{session: 'SESSION', seq: 2}]), /successful/);
    assert.throws(() => f.store.evidence([{session: 'OTHER', seq: 1}]), /Unknown/);
  } finally { f.dispose(); }
});

test('wire projection preserves tools/text and excludes replayed reasoning; Unicode is codepoints', () => {
  const calls = {role: 'assistant', content: [{type: 'reasoning', text: 'private old reasoning'},
    {type: 'tool-call', id: 'a', name: 'read', arguments: '{"path":"source"}'}]};
  const wire = wireRequest({messages: [human, calls, result], maxTokens: 32768,
    tools: [{name: 'read', description: 'original', parameters: {type: 'object'}}]});
  assert.equal(wire.messages.at(-1).content, 'Original source bytes');
  assert.equal(wire.messages.at(-1).tool_call_id, 'a');
  assert.equal(wire.max_tokens, 32768);
  assert.equal(JSON.stringify(wire).includes('private old reasoning'), false);
  assert.equal(chars('🔍漢'), 2);
  assert.throws(() => wireRequest({messages: [{...human, content: [{type: 'image'}]}]}), /text only/);
});

test('settled subagent transcript remains exact report data without active tool calls', () => {
  const report = {role: 'user', source: {kind: 'subagent-settled', form: 'transcript',
    senderSessionId: 'CHILD'}, content: [{type: 'text', text: 'Unproven hypothesis'},
    {type: 'reasoning', text: 'Still needs independent reproduction'},
    {type: 'tool-call', id: 'child-a', name: 'read', arguments: '{"path":"source"}'},
    {type: 'tool-call', id: 'child-b', name: 'bash', arguments: '{"command":"never replay"}'}]};
  const wire = wireRequest({messages: [human, report, human]});
  assert.equal(wire.messages.length, 3);
  assert.equal(wire.messages[1].role, 'user');
  assert.equal(wire.messages.some(m => m.tool_calls || m.tool_call_id), false);
  assert.deepEqual(JSON.parse(wire.messages[1].content.split('\n').slice(1).join('\n')),
    {source: report.source, content: report.content});
  assert.ok(wire.messages[1].content.includes('not pending calls'));
});

test('handoff carries exact current decisions, counterevidence, notes and completed receipts', () => {
  const f = fixture();
  try {
    const note = {role: 'assistant', content: [{type: 'text',
      text: 'The owner guard denied the unauthorized caller. Check the independent path next.'}]};
    const events = [{seq: 0, type: 'assistant/message', data: {message: note}},
      {seq: 1, type: 'tool/call', data: {name: 'read'}},
      {seq: 2, type: 'tool/result', data: {message: result}, sourceEventSeqs: [1]}];
    const s = session(events); f.store.archive(s);
    f.store.write('finding/owner-guard', 0, {status: 'rejected', claim: 'Public write',
      counterevidence: 'Unauthorized-caller test failed', citations: [{session: s.id, seq: 2}]});
    const records = decisionRecords(f.store.records('finding/'));
    const continuity = recentContinuity(f.store, s, [0,1,2]);
    assert.deepEqual(continuity.notes[0].text, note.content[0].text);
    assert.equal(continuity.receipts[0].tool, 'read');
    assert.equal(continuity.receipts[0].isError, false);
    const text = handoffText({policy: '', project: f.store.project, session: s.id,
      pins: [], checkpoint: {id:'checkpoint/SESSION',revision:0,value:null}, gate:{},
      seqs:[0,1,2], records, continuity});
    assert.ok(text.includes('Unauthorized-caller test failed'));
    assert.ok(text.includes(note.content[0].text));
    assert.ok(text.includes('actions already executed'));
    assert.equal(f.store.event(s.id,2).event.data.message.content[0].content[0].text,
      'Original source bytes');
  } finally { f.dispose(); }
});

test('large decision records and notes use explicit locators without clipping or paraphrasing', () => {
  assert.deepEqual(decisionRecords([{id:'coverage/a',revision:1,value:{}},
    {id:'coverage/B',revision:1,value:{}}]).items.map(r => r.id), ['coverage/B','coverage/a']);
  const values = Array.from({length:40}, (_,i) => ({id:`coverage/${String(i).padStart(3,'0')}`,
    revision:1, value:{status:'in_progress',scope:'Exact scope '+ 'x'.repeat(12000)}}));
  const paged = decisionRecords(values);
  assert.equal(paged.items.length,30);
  assert.equal(paged.total,40);
  assert.equal(paged.nextCursor,'coverage/029');
  assert.ok(paged.items.every(r => r.locatorOnly && !r.value));
  const f = fixture();
  try {
    const original = 'Exact oversized assistant note ' + 'x'.repeat(12000);
    const s = session([{seq:0,type:'assistant/message',data:{message:{role:'assistant',
      content:[{type:'text',text:original}]}}}]);
    f.store.archive(s);
    const carried = recentContinuity(f.store,s,[0]);
    assert.equal(carried.notes.length,0);
    assert.equal(carried.omittedNotes,1);
    assert.equal(carried.omittedNoteLocators[0].seq,0);
    assert.equal(f.store.event(s.id,0).event.data.message.content[0].text,original);
  } finally { f.dispose(); }
});

test('workspace identity isolates project archives', () => {
  const f = fixture(); const other = new ProjectStore(f.root, join(f.root, 'different'));
  try {
    f.store.write('coverage/source', 0, {status: 'reviewed'});
    assert.notEqual(other.project, f.store.project);
    assert.equal(other.records('coverage/').length, 0);
  } finally { other.close(); f.dispose(); }
});
