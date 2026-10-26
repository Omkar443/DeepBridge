import {test} from 'node:test';
import assert from 'node:assert/strict';
import {AgentRegistry, BoundedMap, StoreOwners} from '../harness/project-memory/resources.mjs';
import {ProjectStore} from '../harness/project-memory/store.mjs';
import {mkdtempSync, rmSync, mkdirSync} from 'node:fs';
import {resolve} from 'node:path';

test('stopping thousands of agents releases registry keys and bounded budget metadata', () => {
  const agents = new AgentRegistry(8), budgets = new BoundedMap(8);
  for (let i=0; i<5000; i++) {
    const agent = {id: i}; agents.set(String(i), agent); budgets.set(String(i), {fits: true});
    assert.equal(agents.get(String(i)), agent); agents.delete(String(i));
  }
  assert.equal(agents.size, 0); assert.equal(budgets.size, 8);
});

test('store ownership bounds handles and never evicts a leased database across awaits', async () => {
  const owners = new StoreOwners(2), closed = [];
  const create = id => () => ({id, close() {closed.push(id);}});
  const first = owners.lease('first', create('first'));
  owners.get('second', create('second'));
  await Promise.resolve();
  owners.get('third', create('third'));
  assert.deepEqual(closed, ['second']);
  const third = owners.lease('third', create('third'));
  assert.throws(() => owners.get('fourth', create('fourth')), /capacity is busy/);
  owners.close(); assert.deepEqual(closed, ['second']);
  first.release(); third.release(); first.release();
  assert.deepEqual(closed, ['second', 'first', 'third']);
  assert.equal(owners.entries.size, 0);
  assert.throws(() => owners.get('later', create('later')), /disposed/);
});

test('archive quota refuses a new write without deleting existing evidence', () => {
  mkdirSync('.tmp', {recursive: true});
  const root = mkdtempSync(resolve('.tmp/quota-'));
  const store = new ProjectStore(root, root);
  try {
    const event = {type: 'user/message', data: {role: 'user', content: [{type:'text',text:'original'}]}};
    store.archive({id: 'one', seq: 1, eventAt: () => event});
    store.maxBytes = 1;
    assert.throws(() => store.write('checkpoint/one', 0, {task: 'new'}), /storage budget/);
    assert.deepEqual(store.event('one', 0).event, event);
    assert.equal(store.record('checkpoint/one').revision, 0);
  } finally {store.close(); rmSync(root, {recursive: true, force: true});}
});
