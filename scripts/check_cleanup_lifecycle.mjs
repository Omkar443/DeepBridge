// Pinned SDK contract checks. No user sessions, browser or provider is used.
import assert from 'node:assert/strict';
import {mkdtempSync,copyFileSync,symlinkSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,resolve,dirname} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';

const entry=resolve(process.argv[2]),source=dirname(dirname(fileURLToPath(import.meta.url)));
const work=mkdtempSync(join(tmpdir(),'cleanup-lifecycle-'));
try {
  symlinkSync(join(dirname(dirname(entry)),'node_modules'),join(work,'node_modules'),'dir');
  for(const name of ['agent-loop','workspace','projection-cache'])
    copyFileSync(join(source,'harness/chat-cleanup',name+'.mjs'),join(work,name+'.mjs'));
  const {default:Loop}=await import(pathToFileURL(join(work,'agent-loop.mjs')));
  const loop=Object.create(Loop.prototype),live=new Set(['parent','child','survivor']),calls=[];
  loop.runtime={ctx:{sessions:{get:id=>live.has(id)},agents:{get:id=>live.has(id)}}};
  const state=loop.cleanupState();
  assert.throws(()=>loop.beginCleanup(['parent']),/ownership/);
  let finish;
  const setup=loop.admission(()=>new Promise(resolve=>{finish=resolve;}));
  assert.throws(()=>loop.beginCleanup([]),/setup is active/);finish();await setup;
  for(const id of live)state.handles.set(id,{dispose:async()=>{calls.push(id);live.delete(id);}});
  const release=loop.beginCleanup(['parent','child']);
  await assert.rejects(loop.admission(()=>assert.fail('Creation admitted')),/in progress/);
  await loop.retireSessions(['parent','child']);release();
  assert.deepEqual(calls,['child','parent']);assert.deepEqual([...live],['survivor']);
  assert(state.handles.has('survivor'));assert.equal(state.blocked,false);
  state.handles.set('survivor',{dispose:async()=>{throw Error('Lease close failed');}});
  const failedRelease=loop.beginCleanup(['survivor']);
  await assert.rejects(loop.retireSessions(['survivor']),/Lease close failed/);
  assert(live.has('survivor'));failedRelease();

  const {default:Registry}=await import(pathToFileURL(join(work,'workspace.mjs')));
  const registry=Object.create(Registry.prototype),detached=[];
  registry.state={initialized:true,workspaceIds:['project'],archivedSessionIds:['parent','survivor']};
  registry.enqueueOperation=fn=>fn();registry.list=()=>[{detachSession:async id=>detached.push(id)}];
  registry.setState=async value=>{registry.state=value;};
  for(const key of ['headers','sessionPaths','invalidSessionPaths'])registry[key]=new Map([['parent',{}],['survivor',{}]]);
  await registry.retireSessions(['parent']);assert.deepEqual(registry.archivedSessionIds,['survivor']);
  assert.deepEqual(detached,['parent']);assert(!registry.headers.has('parent'));assert(registry.headers.has('survivor'));

  const {default:Cache}=await import(pathToFileURL(join(work,'projection-cache.mjs')));
  const cache=Object.create(Cache.prototype);cache.ctx={get:()=>({cleanupBlocked:new Set(['parent'])})};
  cache.requireTable=()=>assert.fail('Retired cache must never write');await cache.put('parent',{},{});
  console.log(JSON.stringify({native_lifecycle_contract:true,setup_race_refused:true,creation_fenced:true,
    disposal_failure_retains_data:true,unrelated_owner_preserved:true,workspace_indices_consistent:true,late_cache_write_refused:true}));
}finally{rmSync(work,{recursive:true,force:true});}
