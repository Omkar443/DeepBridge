// Real installed SDK discovery/load/watch; no model, website or target requests.
import assert from 'node:assert/strict';
import {mkdtemp, mkdir, writeFile, readFile, rm} from 'node:fs/promises';
import {resolve, join, dirname, sep} from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';

const root=resolve(dirname(fileURLToPath(import.meta.url)),'..');
const sdk=resolve(process.argv[2] || process.env.DSH_PACKAGE_ROOT || '');
const library=resolve(process.argv[3] || join(root,'harness/skills'));
const {FileSystemSkillProvider}=await import(pathToFileURL(join(sdk,
  'node_modules/@deepseek-ai/dsh-skill-filesystem/lib/index.js')));
const warnings=[];
const context={get:()=>undefined,logger:{warn:message=>warnings.push(message)}};
const owner=new AbortController();
const provider=new FileSystemSkillProvider(context,{signal:owner.signal,invalidate(){}}, {
  providerName:'deepbridge-validation',includeDefaultRoots:false,watch:false,
  bundledSkillDir:library,
});
let temporary, watcher;
try {
  const observed=await provider.list({cwd:root});
  const catalog=Array.isArray(observed)?observed:observed.candidates;
  const manifest=JSON.parse(await readFile(join(library,'_sources/manifest.json'),'utf8'));
  assert.ok(catalog.length>=manifest.skills.length+4);
  const entries=new Map(catalog.map(row=>[row.name,row]));
  for(const row of manifest.skills) assert.ok(entries.has(row.name),'Missing imported skill '+row.name);
  for(const name of ['web-security-audit','web-identity-matrix','web-browser-validation',
                     'web-coverage-and-recovery','hunt-idor','hunt-graphql','apk-redteam-pipeline',
                     'tob-variant-analysis','cf-source-security-audit','uc-webhook-trust']) {
    const body=await provider.get(entries.get(name),{});
    assert.equal(body.name,name);
    assert.ok(body.content.length<5000,'Entrypoints must not include the historical dossier');
    assert.equal(body.resourceBase.kind,'directory');
    assert.ok(body.invocation.modelInvocable && body.invocation.userInvocable);
  }
  assert.equal((await provider.get(entries.get('hunt-idor'),{})).metadata.domain,'web');
  assert.equal((await provider.get(entries.get('apk-redteam-pipeline'),{})).metadata.domain,'mobile');
  const tempRoot=join(root,'.tmp');await mkdir(tempRoot,{recursive:true});
  temporary=await mkdtemp(join(tempRoot,'skills-native-'));
  let invalidations=0;
  watcher=new FileSystemSkillProvider(context,{signal:owner.signal,invalidate(){invalidations++;}}, {
    providerName:'skill-watch-validation',includeDefaultRoots:false,bundledSkillDir:temporary,
    watch:true,watchUsePolling:true,watchPollIntervalMs:50,watchStabilityThresholdMs:50,
  });
  await watcher.list({});
  const folder=join(temporary,'local-web-check');await mkdir(folder);
  const path=join(folder,'SKILL.md');
  await writeFile(path,'---\nname: local-web-check\ndescription: Web test fixture.\n---\nFIRST_REVISION');
  for(let attempt=0;attempt<60 && !invalidations;attempt++) await delay(50);
  assert.ok(invalidations,'A new bundle must invalidate the native catalog');
  const current=await watcher.list({});
  const candidate=(Array.isArray(current)?current:current.candidates)[0];
  assert.equal((await watcher.get(candidate,{})).content.trim(),'FIRST_REVISION');
  await writeFile(path,(await readFile(path,'utf8')).replace('FIRST_REVISION','SECOND_REVISION'));
  assert.equal((await watcher.get(candidate,{})).content.trim(),'SECOND_REVISION');
  assert.equal(warnings.length,0,'No skill should disappear due to malformed metadata');
  console.log(JSON.stringify({passed:true,native_discovered:catalog.length,progressive_loads:10,
    watch_invalidation:true,body_refresh_without_restart:true,domain_metadata:true,website_requests:0}));
} finally {
  await watcher?.dispose();await provider.dispose();owner.abort();
  if(temporary) {
    assert.ok(resolve(temporary).startsWith(resolve(root,'.tmp')+sep));
    await rm(temporary,{recursive:true,force:true});
  }
}
