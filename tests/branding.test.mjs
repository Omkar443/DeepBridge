import test from 'node:test';
import assert from 'node:assert/strict';
import {PRODUCT_NAME,BRIDGE_PATH,productTitle,bridgeSVG} from '../harness/branding/identity.mjs';
import {installBranding} from '../harness/branding/presentation.mjs';

test('branding changes only the product title suffix, preserving chat titles and technical identifiers',()=>{
  assert.equal(productTitle('DeepSeek Harness'),PRODUCT_NAME);
  assert.equal(productTitle('DeepSeek API investigation — DeepSeek Harness'),'DeepSeek API investigation — '+PRODUCT_NAME);
  for(const value of ['DeepSeek API investigation','@deepseek-ai/dsh','https://chat.deepseek.com','DeepBridge Harness'])assert.equal(productTitle(value),value);
  assert(bridgeSVG().includes(BRIDGE_PATH));assert(bridgeSVG(true).includes('<rect'));
});

test('branding occupies only identity slots and leaves conversation, Trajectory and mode controls native',()=>{
  const entries=[];
  const ctx={slots:{inject:(_name,fn)=>fn(),register:(options,view)=>entries.push({options,view})},effect(){}};
  const React={createElement:(type,props,...children)=>({type,props,children})};
  installBranding(ctx,React,{name:PRODUCT_NAME,path:BRIDGE_PATH,tagline:'Preview'},'');
  assert.deepEqual(entries.map(e=>e.options.name),['sidebar.brand.mark','sidebar.brand.name','conversation.hero.brand.mark','sidebar.footer.action']);
  const hero=entries.find(e=>e.options.name==='conversation.hero.brand.mark').view();
  assert.equal(hero.children[1].props.role,'heading');assert.equal(hero.children[1].children[0],PRODUCT_NAME);
  assert(!entries.some(e=>e.options.name==='conversation.session'||e.options.name==='conversation.composer.bar'));
});
