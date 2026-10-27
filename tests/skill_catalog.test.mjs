import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,mkdirSync,writeFileSync,rmSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {nativeSkillSnapshot} from '../harness/operations/skills.mjs';

test('nested project catalog includes both native root families even when skills are shadowed',async()=>{
  const area=mkdtempSync(join(tmpdir(),'skill-catalog-'));
  try{
    const cwd=join(area,'project/subdir');mkdirSync(cwd,{recursive:true});mkdirSync(join(area,'project/.git'));
    for(const [family,name]of [['.agents','ancestor-agent'],['.dsh','ancestor-dsh']]){
      const folder=join(area,'project',family,'skills',name);mkdirSync(folder,{recursive:true});
      writeFileSync(join(folder,'SKILL.md'),`---\nname: ${name}\ndescription: synthetic\n---\nFixture`);
    }
    const custom=join(area,'custom-home/skills/custom-check');mkdirSync(custom,{recursive:true});
    writeFileSync(join(custom,'SKILL.md'),'---\nname: custom-check\ndescription: synthetic\n---\nFixture');
    const ctx={agents:{list:()=>[]},skills:{snapshot:async()=>({complete:true,skills:[{name:'custom-check',provider:'filesystem',resourceBase:{kind:'directory',path:custom},invocation:{modelInvocable:true,userInvocable:true}}]})}};
    const value=await nativeSkillSnapshot(ctx,{project:cwd,bundledSkillRoot:join(area,'bundled')});
    assert(value.personal.some(s=>s.name==='ancestor-agent'&&s.source==='project'));
    assert(value.personal.some(s=>s.name==='ancestor-dsh'&&s.source==='project'));
    assert(value.personal.some(s=>s.name==='custom-check'));
    assert.equal(new Set(value.personal.map(s=>s.id)).size,value.personal.length);
  }finally{rmSync(area,{recursive:true,force:true});}
});
