import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,mkdirSync,writeFileSync,rmSync,symlinkSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {DatabaseSync} from 'node:sqlite';
import {filesBelow,inventory,hash,projectKey,segment} from '../harness/chat-cleanup/storage.mjs';
import {installCleanupUI} from '../harness/chat-cleanup/presentation.mjs';
import {selectChats} from '../harness/chat-cleanup/selection.mjs';

test('cleanup includes only selected roots and their recursive owned subagents',()=>{
  const stored=[{id:'grandchild',parentSessionId:'owned',origin:'subagent',cwd:'/second'},
    {id:'parent',cwd:'/first'},{id:'fork',parentSession:'parent',cwd:'/first',isSeeded:true},
    {id:'owned',parentSession:'parent',origin:'subagent',cwd:'/first'},
    {id:'other',cwd:'/second'},{id:'unrelated',parentSession:'other',origin:'subagent',cwd:'/second'}]
    .map(header=>({header}));
  const selected=selectChats(['parent'],stored,['parent','fork','other']);
  assert.deepEqual(selected.headers.map(h=>h.id),['parent','grandchild','owned']);
  assert.deepEqual(selected.children,[{id:'grandchild',project:'/second'},{id:'owned',project:'/first'}]);
  assert.deepEqual(selectChats(['fork'],stored,['parent','fork']).headers.map(h=>h.id),['fork']);
  assert.throws(()=>selectChats(['owned'],stored,['parent']),/Only archived/);
  assert.throws(()=>selectChats(['parent','parent'],stored,['parent']),/Select/);
  assert.throws(()=>selectChats(['parent'],stored,[]),/Only archived/);
  assert.throws(()=>selectChats(['parent'],stored,['parent'],2),/Select fewer/);
  // A newly created owned session must change the preview's selection at commit.
  assert.notDeepEqual(selectChats(['parent'],[...stored,{header:{id:'new',origin:'subagent',parentSession:'parent',cwd:'/first'}}],['parent']).headers,selected.headers);
  stored.find(s=>s.header.id==='owned').header.parentSession='other';
  assert.equal(selected.headers.find(h=>h.id==='owned').parentSession,'parent');
  assert.notDeepEqual(selectChats(['parent'],stored,['parent']).headers,selected.headers);
});

test('storage boundaries reject unsafe paths without blocking explicit deletion of referenced context',()=>{
  const root=mkdtempSync(join(tmpdir(),'cleanup-'));
  try {
    const sessions=join(root,'sessions'),project=join(root,'project'),archives=join(root,'archives');
    mkdirSync(project);mkdirSync(sessions);
    const header={id:'selected',cwd:project};
    const directory=join(sessions,projectKey(project),segment(header.id));mkdirSync(directory,{recursive:true});
    writeFileSync(join(directory,'session.v3.jsonl.zstd'),'synthetic');
    writeFileSync(join(directory,'session.lock'),'');
    writeFileSync(join(directory,'output.md'),'optional output');
    const config={sessionRoot:sessions,archiveRoot:archives};
    const value=inventory(config,[header],[header]);
    assert.equal(value.files.length,3);
    assert.equal(value.files.filter(f=>f.required).length,2);
    assert.throws(()=>filesBelow(sessions,project),/escaped/);
    assert.throws(()=>filesBelow(sessions,directory,[directory]),/protected/);
    assert.equal(filesBelow(sessions,directory,[root]).length,3);
    symlinkSync(project,join(directory,'link'));
    assert.throws(()=>inventory(config,[header],[header]),/Linked/);
    rmSync(join(directory,'link'));
    assert.equal(inventory(config,[header],[header,{id:'child',cwd:project,parentSessionId:'selected'}]).blockers.length,0);
    assert.equal(inventory(config,[header],[header,{id:'child',cwd:project,parentSession:'selected'}]).blockers.length,0);
    const archived=join(archives,hash(project));mkdirSync(archived,{recursive:true});
    const db=new DatabaseSync(join(archived,'project.sqlite'));
    db.exec('CREATE TABLE events(session,seq,json,sha256);CREATE TABLE records(id,revision,json);');
    db.prepare('INSERT INTO events VALUES(?,?,?,?)').run('survivor',0,'{"session":"selected"}','hash');db.close();
    const shared=inventory(config,[header],[header]);
    assert.equal(shared.blockers.length,0);
  } finally {rmSync(root,{recursive:true,force:true});}
});

test('cleanup uses the native settings section without an extra footer action',()=>{
  let renderer,slot;
  installCleanupUI({slots:{inject:(_name,fn)=>fn(),register:(value,component)=>{slot=value;renderer=component;}}},
    {createElement:()=>null});
  assert.equal(slot.name,'settings.section');assert.equal(slot.id,'deepbridge-chat-cleanup');assert.equal(slot.label(),'Chat cleanup');assert.equal(typeof renderer,'function');
});

test('session path encodings are injective for unsafe ids and bounded for projects',()=>{
  assert.notEqual(segment('../selected'),segment('..selected'));
  assert.equal(segment('a/b'),'a~002Fb');
  assert.equal(segment('a~b'),'a~007Eb');
  assert.equal(projectKey('/a/b'),'--a-b--');
  assert(projectKey('/'+ 'a'.repeat(1000)).length<=255);
});
