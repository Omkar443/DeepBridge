import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp, writeFile, mkdir, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {sourceSnapshot} from '../harness/target-browser/snapshot.mjs';

test('source snapshots hash exact workspace files and detect changes and deletion', async () => {
  const root = await mkdtemp(join(tmpdir(), 'audit-source-'));
  try {
    await writeFile(join(root, 'auth.py'), 'original');
    const manifest = {files:['shared.py'], checks:[{id:'auth',files:['auth.py']}]};
    const first = await sourceSnapshot(root, manifest);
    await writeFile(join(root, 'auth.py'), 'changed');
    const second = await sourceSnapshot(root, manifest);
    assert.notEqual(first.sources['auth.py'], second.sources['auth.py']);
    await rm(join(root, 'auth.py'));
    assert.deepEqual((await sourceSnapshot(root, manifest)).sources, {});
    for (const path of ['../secret','.env','nested/.env.local','/outside','C:/secrets','folder\\secret'])
      await assert.rejects(sourceSnapshot(root, {checks:[{id:'bad',files:[path]}]}));
  } finally {await rm(root, {recursive:true,force:true});}
});
