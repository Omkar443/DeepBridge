// Actual pinned-SDK storage round trips, with disposable logs only.
import {createRequire} from 'node:module';
import {mkdtempSync,mkdirSync,cpSync,symlinkSync,readFileSync,rmSync} from 'node:fs';
import {join,resolve,dirname} from 'node:path';
import {tmpdir} from 'node:os';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';
const entry=resolve(process.argv[2]||'');
const require=createRequire(join(dirname(dirname(entry)),'package.json'));
const {Context}=require('@deepseek-ai/cordis');
const Original=require('@deepseek-ai/dsh-session-persistence-jsonl').default;
const {Session,KNOWN_SESSION_EVENT_TYPES}=require('@deepseek-ai/dsh-session');
const work=mkdtempSync(join(tmpdir(),'deepbridge-persistence-check-'));
let checks=0;
try {
  const moduleRoot=join(work,'recovery-ui');mkdirSync(moduleRoot);
  for(const name of ['persistence.mjs','notices.mjs'])cpSync(new URL('../harness/recovery-ui/'+name,import.meta.url),join(moduleRoot,name));
  symlinkSync(join(dirname(dirname(entry)),'node_modules'),join(moduleRoot,'node_modules'),'dir');
  const Adapter=(await import(pathToFileURL(join(moduleRoot,'persistence.mjs')))).default;
  for(const compression of ['none','zstd']) {
    const root=join(work,compression),ctx=new Context();
    const original=new Original(ctx,{root,compression});
    const session=Session.create('legacy-'+compression);
    session.append('deepbridge/recovery',{reason:'waiting_login',attempt:1});
    const writer=await original.create(session.header);
    await writer.append(session.snapshotEvents());await writer.flush();await writer.close();
    const path=await original.resolveCurrentLog(session.id),before=readFileSync(path);
    const adapted=new Adapter(new Context(),{root,compression});
    const stored=await adapted.open(session.id,'read'),read=await stored.read();await stored.close();
    assert.equal(read.events[0].ignorable,true);
    assert.deepEqual(readFileSync(path),before,'legacy bytes changed');
    const restored=Session.fromRestore(session.id,read.events,session.header,0,'detached');
    assert.equal(restored.eventAt(0).data.reason,'waiting_login');checks++;
    const next=Session.create('new-'+compression);
    next.append('deepbridge/recovery',{reason:'waiting_transport',attempt:1});
    const handle=await adapted.create(next.header);await handle.append(next.snapshotEvents());await handle.flush();await handle.close();
    const cold=new Original(new Context(),{root,compression});
    const reader=await cold.open(next.id,'read');assert.equal((await reader.read()).events[0].ignorable,true);await reader.close();checks++;
    const malformed=Session.create('malformed-'+compression);malformed.append('deepbridge/recovery',{reason:'arbitrary-untrusted',attempt:1});
    const invalid=await original.create(malformed.header);await invalid.append(malformed.snapshotEvents());await invalid.flush();await invalid.close();
    await assert.rejects(adapted.open(malformed.id,'read'),/refused|unsupported/i);checks++;
    const empty=Session.create('empty-'+compression),emptyWriter=await adapted.create(empty.header);
    await emptyWriter.flush();await emptyWriter.close();
    const emptyReader=await adapted.open(empty.id,'read');assert.equal((await emptyReader.read()).events.length,0);await emptyReader.close();checks++;
    const foreign=Session.create('foreign-'+compression);foreign.append('foreign/required',{value:1});
    const foreignHandle=await original.create(foreign.header);await foreignHandle.append(foreign.snapshotEvents());await foreignHandle.flush();await foreignHandle.close();
    await assert.rejects(adapted.open(foreign.id,'read'),/unknown|unsupported/i);checks++;
  }
  assert.equal(KNOWN_SESSION_EVENT_TYPES.has('deepbridge/recovery'),false,'global vocabulary was modified');
  console.log(JSON.stringify({checks,legacy_originals_unchanged:true,new_logs_readable_without_adapter:true,unknown_required_events_refused:true}));
}finally{rmSync(work,{recursive:true,force:true});}
