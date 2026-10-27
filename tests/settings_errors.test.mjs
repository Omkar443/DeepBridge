import test from 'node:test';
import assert from 'node:assert/strict';
import {installOperationsUI} from '../harness/operations/presentation.mjs';
import {mountSettings,button,text,settle,nodes} from './settings_harness.mjs';
import {createFeatureSections} from '../harness/operations/features-ui.mjs';
import {createRetestSection} from '../harness/operations/retest-ui.mjs';
import {createRehearsalSection} from '../harness/operations/rehearsal-ui.mjs';
import {readFileSync} from 'node:fs';

test('Inspect chat navigates to the conversation rather than only staging its data',async()=>{
  const oldFetch=globalThis.fetch,opened=[];
  globalThis.fetch=async(_url,{body})=>({ok:true,json:async()=>JSON.parse(body).op==='snapshot'?
    {native:{sessions:[],jobs:[]},gateway:{state:'connected',workers:[],requests:[]},update:{state:'idle'}}:
    {continuity:[{session_key:'known',confirmed_turns:1}],chats:[{id:'archived-B',session_key:'known'}],actions:[],targets:[],interrupted_requests:[]}});
  const app=mountSettings((ctx,React,ui)=>{
    ctx.sessions={open(){throw Error('Projection staging alone does not navigate');}};
    ctx.uiWorkspace={openSession:id=>opened.push(id)};
    installOperationsUI(ctx,React,ui);
  });
  try {
    app.render();await settle();button(app.render(),'Recovery').props.onClick();app.render();await settle();
    button(app.render(),'Inspect chat').props.onClick();assert.deepEqual(opened,['archived-B']);
  } finally {app.unmount();globalThis.fetch=oldFetch;}
});

for(const flags of [{archived:true},{origin:'subagent'}])test('Recovery avoids invalid direct navigation for '+JSON.stringify(flags),async()=>{
  const oldFetch=globalThis.fetch;
  globalThis.fetch=async(_url,{body})=>({ok:true,json:async()=>JSON.parse(body).op==='snapshot'?
    {native:{sessions:[],jobs:[]},gateway:{state:'connected',workers:[],requests:[]},update:{state:'idle'}}:
    {continuity:[{session_key:'known',confirmed_turns:1}],chats:[{id:'retained',session_key:'known',...flags}],actions:[],targets:[],interrupted_requests:[]}});
  const app=mountSettings(installOperationsUI);
  try{app.render();await settle();button(app.render(),'Recovery').props.onClick();app.render();await settle();
    const tree=app.render();assert(!button(tree,'Inspect chat'));assert(text(tree).includes(flags.archived?'Archived chat.':'Owned subagent context.'));
  }finally{app.unmount();globalThis.fetch=oldFetch;}
});
test('healthy Activity polling cannot hide a failed Recovery load',async()=>{
  const originalSet=globalThis.setTimeout,originalClear=globalThis.clearTimeout,timers=[];
  globalThis.setTimeout=(fn,ms)=>{const token={fn,ms};timers.push(token);return token;};globalThis.clearTimeout=()=>{};
  let recovered=false,actionHealthy=false;
  const snapshot={native:{sessions:[],jobs:[]},gateway:{state:'connected',active_workers:0,queued_requests:0,workers:[],requests:[]},update:{state:'idle'}};
  globalThis.fetch=async(_url,{body})=>{
    const op=JSON.parse(body).op;
    if(op==='recovery'&&!recovered)return {ok:false,json:async()=>({error:'Synthetic Recovery failure'})};
    if(op==='recover')return actionHealthy?{ok:true,json:async()=>({state:'focused'})}:{ok:false,json:async()=>({error:'Synthetic action failure'})};
    return {ok:true,json:async()=>op==='snapshot'?snapshot:{continuity:[],actions:[],targets:[],interrupted_requests:[],chats:[]}};
  };
  const app=mountSettings(installOperationsUI);
  try{
    app.render();await settle();let tree=app.render();button(tree,'Recovery').props.onClick();app.render();await settle();tree=app.render();
    assert(text(tree).includes('Synthetic Recovery failure'));assert(!text(tree).includes('Loading receipts…'));
    await timers.find(t=>t.ms===2000).fn();await settle();tree=app.render();assert(text(tree).includes('Synthetic Recovery failure'));
    recovered=true;await timers.find(t=>t.ms===4000).fn();await settle();tree=app.render();
    assert(!text(tree).includes('Synthetic Recovery failure'));assert(text(tree).includes('No captured target actions.'));
    await button(tree,'Show provider login window').props.onClick();tree=app.render();assert(text(tree).includes('Synthetic action failure'));
    await timers.find(t=>t.ms===2000).fn();tree=app.render();assert(text(tree).includes('Synthetic action failure'));
    actionHealthy=true;await button(tree,'Show provider login window').props.onClick();tree=app.render();assert(!text(tree).includes('Synthetic action failure'));
  }finally{app.unmount();globalThis.setTimeout=originalSet;globalThis.clearTimeout=originalClear;}
});

for(const [label,creator,value]of [['Retest',createRetestSection,{evidence:[],reviews:[],targets:[]}],
  ['Rehearsal',createRehearsalSection,{cases:[],fixtures:[],evidence:[],failures:[]}]] )
test(label+' clears only its recovered polling error',async()=>{
  const originalSet=globalThis.setTimeout,originalClear=globalThis.clearTimeout,timers=[];let calls=0;
  globalThis.setTimeout=(fn,ms)=>{const token={fn,ms};timers.push(token);return token;};globalThis.clearTimeout=()=>{};
  const app=mountSettings((ctx,React,ui)=>ctx.slots.register({},creator(React,ui).create(async()=>{if(++calls===1)throw Error('Synthetic polling outage');return value;})));
  try{
    app.render();await settle();assert(text(app.render()).includes('Synthetic polling outage'));
    assert(!text(app.render()).includes('Loading local rehearsals…'));
    assert(!text(app.render()).includes('Loading captured evidence…'));
    assert(text(app.render()).includes('Retrying the connection…'));
    await timers[0].fn();await settle();assert(!text(app.render()).includes('Synthetic polling outage'));
  }finally{app.unmount();globalThis.setTimeout=originalSet;globalThis.clearTimeout=originalClear;}
});

test('budget placeholder clears selection and reselecting the same target restores its form',async()=>{
  const data={targets:[{target:'a'.repeat(16),origin:'https://fixture.invalid',accounts:1,budget:{policy:{enabled:false,requests:1000},revision:0,active:0,remaining:{}}}]};
  const app=mountSettings((ctx,React,ui)=>ctx.slots.register({},createFeatureSections(React,ui).find(s=>s.id==='deepbridge-budgets').create(async()=>data)));
  try{
    app.render();await settle();app.render();let tree=app.render();
    assert(button(tree,'Save shared limits'));
    nodes(tree).find(n=>n.type==='select').props.onChange({target:{value:''}});app.render();tree=app.render();
    assert(text(tree).includes('Choose a declared target to inspect'));assert(!button(tree,'Save shared limits'));
    nodes(tree).find(n=>n.type==='select').props.onChange({target:{value:'a'.repeat(16)}});app.render();tree=app.render();
    assert(button(tree,'Save shared limits'));assert.equal(nodes(tree).find(n=>n.props['aria-label']==='Requests per window').props.value,1000);
  }finally{app.unmount();}
});

test('Retest source and generated client retain clean UTF-8 punctuation',()=>{
  for(const file of ['../harness/operations/retest-ui.mjs','../harness/operations/client.js']){
    const source=readFileSync(new URL(file,import.meta.url),'utf8');
    assert(!source.includes('\u00c2\u00b7'));assert(!source.includes('\u00e2\u20ac\u00a6'));
    assert(source.includes('Loading captured evidence\u2026'));
  }
});
