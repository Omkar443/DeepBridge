import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdir, mkdtemp, writeFile, rm} from 'node:fs/promises';
import {resolve, join} from 'node:path';
import {exactSource} from '../harness/project-memory/source.mjs';

test('exact source pages recover long-line tails and Unicode with a stable hash',async()=>{
  await mkdir('.tmp',{recursive:true});const root=await mkdtemp(resolve('.tmp/exact-source-'));
  try {
    const original='\ufeff'+'x'.repeat(2500)+'DECISIVE_TAIL漢🙂\r\n';
    await writeFile(join(root,'source.txt'),original);
    let offset=0,hash,text='';
    do {
      const page=await exactSource({path:'source.txt',offset,limit:333,sha256:hash},root);
      hash ??=page.sha256;text+=page.text;offset=page.nextOffset;
      assert.equal(page.totalChars,Array.from(original).length);
    } while(offset!==null);
    assert.equal(text,original);
    await writeFile(join(root,'source.txt'),'Changed source');
    await assert.rejects(exactSource({path:'source.txt',sha256:hash},root),/changed between pages/);
    await assert.rejects(exactSource({path:'../outside',offset:-1},root),/nonnegative/);
    await writeFile(join(root,'bad.bin'),Buffer.from([0xff,0xfe]));
    await assert.rejects(exactSource({path:'bad.bin'},root),/encoded data/);
  } finally {await rm(root,{recursive:true});}
});
