import {test} from 'node:test';
import assert from 'node:assert/strict';
import {contextBudget, needsHandoff} from '../harness/project-memory/budget.mjs';

const options = {messages: [{role: 'user', content: [{type: 'text', text: 'Measure only'}]}]};
const gateway = 'http://127.0.0.1:8002';

test('capacity policy keeps fitting histories and hands off only overflow by default', () => {
  const base = {limit_chars: 100000, handoff_chars: 100000};
  for (const serialized_chars of [89999, 90000, 99000, 100000])
    assert.equal(needsHandoff({...base, serialized_chars, fits: true}), false);
  assert.equal(needsHandoff({...base, serialized_chars: 100001, fits: false}), true);
  assert.equal(needsHandoff({...base, handoff_chars: 90000, serialized_chars: 95000, fits: true}), true);
});

test('UTF-8 admission preserves the byte guard even when character count fits', async () => {
  const budget = {limit_chars: 900000, handoff_chars: 900000, serialized_chars: 500000,
    serialized_bytes: 1500000, limit_bytes: 900000, fits: false};
  assert.deepEqual(await contextBudget(options, gateway, undefined, async () => Response.json(budget)), budget);
  assert.equal(needsHandoff(budget), true);
  for (const invalid of [{...budget, fits: true}, {...budget, limit_bytes: undefined},
    {...budget, serialized_bytes: -1}])
    await assert.rejects(contextBudget(options, gateway, undefined, async () => Response.json(invalid)), {code: 'TRANSPORT'});
});

test('preflight validation, auth, rate and oversized admission failures retain typed causes', async () => {
  for (const [status, kind, code] of [[400, 'invalid_request_error', 'INVALID_REQUEST'],
    [400, 'context_length_exceeded', 'CONTEXT_WINDOW_EXCEEDED'],
    [401, 'invalid_api_key', 'AUTH'], [429, 'server_busy', 'RATE_LIMIT'],
    [413, 'request_too_large', 'CONTEXT_WINDOW_EXCEEDED'], [503, 'server_busy', 'TRANSPORT']]) {
    let calls = 0;
    await assert.rejects(contextBudget(options, gateway, undefined, async () => {
      calls++;
      return Response.json({error: {code: kind, message: 'Public validation reason'}}, {status});
    }), error => error.code === code && error.message.includes('Public validation reason') &&
      error.message.includes('No browser request sent'));
    assert.equal(calls, 1);
  }
});

test('preflight accepts authoritative measured budget and rejects malformed success', async () => {
  const budget = {limit_chars: 100000, serialized_chars: 110000, handoff_chars: 75000, fits: false};
  assert.deepEqual(await contextBudget(options, gateway, undefined, async () => Response.json(budget)), budget);
  for (const invalid of [{...budget, fits: true}, {...budget, handoff_chars: null},
    {...budget, serialized_chars: -1}, {...budget, limit_chars: 0}]) {
    await assert.rejects(contextBudget(options, gateway, undefined, async () => Response.json(invalid)),
      {code: 'TRANSPORT'});
  }
});

test('preflight projection and connection failures are typed without replay', async () => {
  let calls = 0;
  const fetchImpl = async () => { calls++; throw new Error('Network failed'); };
  await assert.rejects(contextBudget({...options, messages: [{role: 'user', content: [{type: 'image'}]}]},
    gateway, undefined, fetchImpl), {code: 'INVALID_REQUEST'});
  assert.equal(calls, 0);
  await assert.rejects(contextBudget(options, gateway, undefined, fetchImpl), {code: 'TRANSPORT'});
  assert.equal(calls, 1);
});
