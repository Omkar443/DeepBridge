import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,mkdirSync,writeFileSync,rmSync,symlinkSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {DatabaseSync} from 'node:sqlite';
import {filesBelow,inventory,hash,projectKey,segment} from '../harness/chat-cleanup/storage.mjs';
import {installCleanupUI} from '../harness/chat-cleanup/presentation.mjs';

test('storage boundaries reject traversal, project files, links and shared evidence',()=>{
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
    assert(inventory(config,[header],[header,{id:'child',cwd:project,parentSessionId:'selected'}]).blockers.length);
    const archived=join(archives,hash(project));mkdirSync(archived,{recursive:true});
    const db=new DatabaseSync(join(archived,'project.sqlite'));
    db.exec('CREATE TABLE events(session,seq,json,sha256);CREATE TABLE records(id,revision,json);');
    db.prepare('INSERT INTO events VALUES(?,?,?,?)').run('survivor',0,'{"session":"selected"}','hash');db.close();
    assert(inventory(config,[header],[header]).blockers.some(b=>b.includes('references')));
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
