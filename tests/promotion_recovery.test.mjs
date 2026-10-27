import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,mkdirSync,writeFileSync,existsSync,rmSync,readdirSync,renameSync,readFileSync} from 'node:fs';
import {spawnSync} from 'node:child_process';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {promoteSkill,recoverPromotions,skillVersion} from '../harness/operations/skills.mjs';

for(const phase of ['backup','receipt'])test('abrupt promotion crash after '+phase+' recovers a complete owned version',()=>{
  const area=mkdtempSync(join(tmpdir(),'promotion-recovery-'));
  try{
    const config={bundledSkillRoot:join(area,'source'),managedSkillRoot:join(area,'managed/skills'),stateRoot:join(area,'state')};
    const source=join(config.bundledSkillRoot,'owned-check');mkdirSync(source,{recursive:true});mkdirSync(config.stateRoot);
    const definition='---\nname: owned-check\ndescription: synthetic\n---\n';
    writeFileSync(join(source,'SKILL.md'),definition+'old');const old=skillVersion(source);
    promoteSkill(config,'owned-check',old);
    writeFileSync(join(source,'SKILL.md'),definition+'new');const next=skillVersion(source);
    const moduleURL=new URL('../harness/operations/skills.mjs',import.meta.url).href;
    const runner=`import fs from 'node:fs';import {syncBuiltinESMExports} from 'node:module';import {basename} from 'node:path';
      const actual=fs.renameSync;fs.renameSync=(source,target)=>{actual(source,target);
        if(${JSON.stringify(phase)}==='backup'?basename(target)==='previous':basename(target)==='skill-promotions.json')process.exit(97);};
      syncBuiltinESMExports();const {promoteSkill}=await import(${JSON.stringify(moduleURL)});
      promoteSkill(${JSON.stringify(config)},'owned-check',${JSON.stringify(next)});`;
    const child=spawnSync(process.execPath,['--input-type=module','-e',runner],{encoding:'utf8'});
    assert.equal(child.status,97,child.stderr);
    const result=recoverPromotions(config);
    assert.deepEqual(result.blocked,[]);assert.deepEqual(result.recovered,['owned-check']);
    assert.equal(skillVersion(join(config.managedSkillRoot,'owned-check')),phase==='backup'?old:next);
    assert.equal(readdirSync(join(config.stateRoot,'skill-transactions')).length,0);
    assert.equal(readdirSync(join(area,'managed')).filter(n=>n.startsWith('.skill-promotion-')).length,0);
    assert(existsSync(join(source,'SKILL.md')));
  }finally{rmSync(area,{recursive:true,force:true});}
});

test('legacy orphan restores only its receipt-verified previous bundle and retains candidate files',()=>{
  const area=mkdtempSync(join(tmpdir(),'legacy-promotion-'));
  try{
    const config={bundledSkillRoot:join(area,'source'),managedSkillRoot:join(area,'managed/skills'),stateRoot:join(area,'state')};
    const source=join(config.bundledSkillRoot,'owned-check');mkdirSync(source,{recursive:true});mkdirSync(config.stateRoot);
    writeFileSync(join(source,'SKILL.md'),'---\nname: owned-check\ndescription: synthetic\n---\nold');
    const expected=skillVersion(source);promoteSkill(config,'owned-check',expected);
    const stage=mkdtempSync(join(area,'managed/.skill-promotion-'));
    renameSync(join(config.managedSkillRoot,'owned-check'),join(stage,'previous'));
    mkdirSync(join(stage,'candidate'));writeFileSync(join(stage,'candidate','authored.txt'),'retain this');
    assert.deepEqual(recoverPromotions(config).recovered,['owned-check']);
    assert.equal(skillVersion(join(config.managedSkillRoot,'owned-check')),expected);
    assert.equal(readFileSync(join(stage,'candidate','authored.txt'),'utf8'),'retain this');
  }finally{rmSync(area,{recursive:true,force:true});}
});
