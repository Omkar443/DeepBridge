import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync, mkdirSync, rmSync} from 'node:fs';
import {resolve} from 'node:path';
import {ProjectStore, wireRequest} from '../harness/project-memory/store.mjs';
import {restoreContext} from '../harness/project-memory/evidence.mjs';

function fixture() {
  mkdirSync('.tmp', {recursive:true});
  const root=mkdtempSync(resolve('.tmp/context-integrity-'));
  const store=new ProjectStore(root,root);
  return {store,close(){store.close();rmSync(root,{recursive:true});}};
}
const text=(role,value,source)=>({role,...(source ? {source} : {}),content:[{type:'text',text:value}]});
const event=(seq,type,message)=>({seq,type,data:{message}});
const checkpoint=id=>text('user','Reduced checkpoint',{kind:'plugin',plugin:'compact',compactionId:id});

test('explicit chat deletion removes originals and invalidates citations without resurrecting context',()=>{
  const f=fixture();
  try{
    const s={id:'deleted',seq:1,eventAt:()=>event(0,'user/message',text('user','PRIVATE_DELETED_CONTEXT'))};
    f.store.archive(s);
    f.store.write('manifest/survivor',0,{citations:[{session:'deleted',seq:0}],constraints:[],pending_decision:''});
    f.store.write('finding/shared',0,{status:'verified',claim:'Requires recheck',citations:[{session:'deleted',seq:0}]});
    f.store.db.prepare('DELETE FROM events WHERE session=?').run('deleted');
    f.store.db.prepare('INSERT INTO deleted_sessions VALUES(?)').run('deleted');
    assert.throws(()=>f.store.archive(s),e=>e.code==='EVIDENCE_DELETED');
    assert.throws(()=>f.store.event('deleted',0),e=>e.code==='EVIDENCE_DELETED');
    assert.equal(f.store.record('finding/shared').value.status,'hypothesis');
    assert.equal(f.store.gate().unresolvedCount,1);
    const output=restoreContext({messages:[text('user','New work')]},f.store,{id:'survivor'});
    assert.equal(output.manifest.complete,false);
    assert.equal(output.manifest.unavailable_evidence[0].reason,'source_chat_deleted');
    assert(!JSON.stringify(output).includes('PRIVATE_DELETED_CONTEXT'));
    assert(JSON.stringify(output).includes('explicitly deleted by the user'));
  }finally{f.close();}
});

test('nested prior handoffs restore exact ordered originals including counterevidence',()=>{
  const f=fixture();
  try {
    const originals=[text('user','Keep constraint Α and source 漢🙂'),
      text('assistant','Rejected hypothesis; negative control denied access')];
    const events=[event(0,'user/message',originals[0]),event(1,'assistant/message',originals[1]),
      {seq:2,type:'compaction/summary',data:{compactionId:'one',shadowedSeqs:[0,1]}},
      event(3,'user/message',checkpoint('one')),
      {seq:4,type:'compaction/summary',data:{compactionId:'two',shadowedSeqs:[3]}}];
    const s={id:'S',seq:events.length,eventAt:i=>events[i]};f.store.archive(s);
    const out=restoreContext({messages:[checkpoint('two'),text('user','Decide next')]},f.store,s);
    assert.deepEqual(out.options.messages.slice(1,3),originals);
    assert.equal(out.options.messages.at(-1).content[0].text,'Decide next');
    assert.equal(out.manifest.restored_checkpoints.length,2);
    assert.ok(JSON.stringify(wireRequest(out.options)).includes('negative control denied access'));
  } finally {f.close();}
});

test('active manifest automatically quotes complete original results without executing them',()=>{
  const f=fixture();
  try {
    const original={role:'user',source:{kind:'tool',callId:'old'},content:[{type:'tool-result',
      toolCallId:'old',content:[{type:'text',text:'Exact private fixture denied; do not assume a leak.'}]}]};
    const events=[event(0,'tool/result',original)];
    const s={id:'S',seq:1,eventAt:i=>events[i]};f.store.archive(s);
    f.store.write('manifest/S',0,{citations:[{session:'S',seq:0}],constraints:['Do not repeat completed writes'],pending_decision:'Choose a justified next action'});
    const out=restoreContext({messages:[text('user','Continue the current task')]},f.store,s);
    const wire=wireRequest(out.options);
    assert.equal(wire.messages.length,2);
    assert.ok(wire.messages[0].content.includes('Exact private fixture denied'));
    assert.ok(wire.messages[0].content.includes('Do not repeat completed writes'));
    assert.equal(wire.messages.some(m=>m.tool_calls||m.tool_call_id),false);
    assert.equal(out.manifest.complete,true);
    assert.equal(f.store.record('manifest/S').revision,1);
  } finally {f.close();}
});

test('missing membership, corrupt original and cyclic handoffs fail without sending partial context',()=>{
  const f=fixture();
  try {
    const s={id:'S',seq:0,eventAt(){throw Error('unexpected');}};
    assert.throws(()=>restoreContext({messages:[checkpoint('missing')]},f.store,s),/unavailable/);
    const events=[event(0,'user/message',checkpoint('loop')),
      {seq:1,type:'compaction/summary',data:{compactionId:'loop',shadowedSeqs:[0]}}];
    s.seq=2;s.eventAt=i=>events[i];f.store.archive(s);
    assert.throws(()=>restoreContext({messages:[checkpoint('loop')]},f.store,s),/Cyclic/);
    f.store.db.prepare('UPDATE events SET json=? WHERE seq=0').run('{}');
    assert.throws(()=>restoreContext({messages:[checkpoint('loop')]},f.store,s),/integrity/);
  } finally {f.close();}
});

test('current checkpoint decisions remain verbatim even without evidence citations',()=>{
  const f=fixture();
  try {
    f.store.write('checkpoint/S',0,{task:'Current objective',decisions:['Reject the stale claim'],
      nextActions:['Inspect the missing dependency'],counterevidence:'The independent control denied it'});
    const out=restoreContext({messages:[text('user','Continue')]},f.store,{id:'S'});
    assert.equal(out.changed,true);
    const value=JSON.stringify(wireRequest(out.options));
    assert.ok(value.includes('Reject the stale claim'));
    assert.ok(value.includes('Inspect the missing dependency'));
    assert.ok(value.includes('The independent control denied it'));
    assert.equal(out.options.messages.at(-1).content[0].text,'Continue');
  } finally {f.close();}
});
