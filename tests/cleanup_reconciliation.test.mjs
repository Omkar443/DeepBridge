import test from 'node:test';
import assert from 'node:assert/strict';
import {installCleanupUI} from '../harness/chat-cleanup/presentation.mjs';
import {mountSettings,nodes,text,button,settle} from './settings_harness.mjs';
import {restoreCleanupConnection} from '../harness/chat-cleanup/reconnect.mjs';

test('confirmed cleanup reconnects native read channels and clears only deleted selection',async()=>{
  for(const current of ['deleted','survivor']){
    const calls=[];
    const ctx={sessions:{list:{getSnapshot:()=>({current})},clear:()=>calls.push('clear'),refresh:async()=>calls.push('refresh')},
      connection:{reconnect:()=>calls.push('reconnect'),state:{getSnapshot:()=> 'connected'}}};
    assert(await restoreCleanupConnection(ctx,['deleted']));
    assert.deepEqual(calls,current==='deleted'?['clear','reconnect','refresh']:['reconnect','refresh']);
  }
});

test('native recovery is bounded when refresh or the live channel never settles',async()=>{
  let time=0;
  const ctx={sessions:{list:{getSnapshot:()=>({})},refresh:async()=>{}},
    connection:{reconnect(){},state:{getSnapshot:()=> 'connecting'}}};
  assert.equal(await restoreCleanupConnection(ctx,[],()=>true,{now:()=>time,sleep:async ms=>{time+=ms;},timeoutMs:400}),false);
  ctx.sessions.refresh=()=>new Promise(()=>{});
  assert.equal(await restoreCleanupConnection(ctx,[],()=>true,{timeoutMs:10}),false);
});

test('seamless deletion refreshes sessions without reconnecting the transport',async()=>{
  const calls=[],ctx={sessions:{list:{getSnapshot:()=>({current:'deleted'})},clear:()=>calls.push('clear'),refresh:async()=>calls.push('refresh')},
    connection:{reconnect:()=>{throw Error('Must stay connected');},state:{getSnapshot:()=> 'connected'}}};
  assert(await restoreCleanupConnection(ctx,['deleted'],()=>true,{reconnect:false}));
  assert.deepEqual(calls,['clear','refresh']);
});

test('completed deletion reloads a stale view at most once without repeating cleanup',async()=>{
  const previousWindow=globalThis.window,saved=new Map([['deepbridge-cleanup-pending','b'.repeat(32)],
    ['deepbridge-cleanup-context',JSON.stringify({mode:'delete',ids:['deleted']})]]),calls=[];
  let reloads=0;
  globalThis.window={location:{reload:()=>reloads++}};
  globalThis.sessionStorage={getItem:k=>saved.get(k)??null,setItem:(k,v)=>saved.set(k,v),removeItem:k=>saved.delete(k)};
  globalThis.fetch=async(_url,{body})=>{calls.push(JSON.parse(body).op);return {ok:true,json:async()=>({state:'completed',chats_removed:1})};};
  const app=mountSettings((ctx,React,ui)=>installCleanupUI(ctx,React,ui,async()=>false));
  try{
    app.render();await settle();let tree=app.render();assert.equal(reloads,1);
    assert(button(tree,'Reload Harness view'));assert(saved.has('deepbridge-cleanup-pending'));
    button(tree,'Inspect cleanup status').props.onClick();await settle();tree=app.render();
    assert.equal(reloads,1);assert.deepEqual(calls,['status','status']);assert(!calls.includes('commit'));
  }finally{app.unmount();globalThis.window=previousWindow;}
});
for(const mode of ['delete','cache'])test('lost accepted '+mode+' response reconciles the pre-saved receipt without resending',async()=>{
  const saved=new Map(),id='a'.repeat(32),calls=[];let savedBeforeSend=false;
  globalThis.sessionStorage={getItem:k=>saved.get(k)??null,setItem:(k,v)=>saved.set(k,v),removeItem:k=>saved.delete(k)};
  globalThis.fetch=async(_url,{body})=>{
    const request=JSON.parse(body);calls.push(request.op);
    if(request.op==='commit'){savedBeforeSend=saved.get('deepbridge-cleanup-pending')===id;throw Error('Accepted reply lost');}
    const value=request.op==='list'?{items:[{id:'archived',title:'Synthetic',bytes:1}]}:request.op==='status'?{state:'completed',bytes_removed:1}:
      {id,mode,chats:1,files:[],cacheFiles:[],protectedProjects:[],warnings:[],cacheRecords:[],reconnect:mode==='delete'};
    return {ok:true,json:async()=>value};
  };
  const app=mountSettings(installCleanupUI);
  try {
    app.render();await settle();let tree=app.render();
    nodes(tree).find(n=>n.type==='select').props.onChange({target:{value:mode}});tree=app.render();
    nodes(tree).find(n=>n.type==='input'&&n.props.type==='checkbox').props.onChange();tree=app.render();
    await button(tree,'Review cleanup').props.onClick();tree=app.render();
    nodes(tree).find(n=>n.type==='input'&&n.props.type==='checkbox').props.onChange({target:{checked:true}});tree=app.render();
    await button(tree,mode==='delete'?'Delete permanently':'Clear temporary data').props.onClick();tree=app.render();
    assert(savedBeforeSend);assert.equal(calls.filter(op=>op==='commit').length,1);assert(calls.includes('status'));
    assert(!saved.has('deepbridge-cleanup-pending'));assert(!button(tree,'Delete permanently'));
    assert(!text(tree).includes('Preview again before retrying.'));assert(text(tree).includes('Cleanup completed.'));
  }finally{app.unmount();}
});

test('failed archived-chat discovery is unavailable rather than an empty success',async()=>{
  globalThis.sessionStorage={getItem:()=>null,setItem(){},removeItem(){}};
  let healthy=false;
  globalThis.fetch=async()=>{if(!healthy)throw Error('Synthetic stored log unavailable');return{ok:true,json:async()=>({items:[]})};};
  const app=mountSettings(installCleanupUI);
  try{
    app.render();await settle();let tree=app.render();
    assert(text(tree).includes('listing is unavailable'));assert(!text(tree).includes('No archived chats to clean.'));
    assert(button(tree,'Review cleanup').props.disabled);
    healthy=true;await button(tree,'Refresh').props.onClick();tree=app.render();
    assert(text(tree).includes('No archived chats to clean.'));assert(!text(tree).includes('listing is unavailable'));
  }finally{app.unmount();}
});

test('Inspect cleanup status resolves an unverified receipt without repeating cleanup',async()=>{
  const saved=new Map([['deepbridge-cleanup-pending','f'.repeat(32)]]),calls=[];
  let healthy=false;
  globalThis.sessionStorage={getItem:k=>saved.get(k)??null,setItem:(k,v)=>saved.set(k,v),removeItem:k=>saved.delete(k)};
  globalThis.fetch=async(_url,{body})=>{
    const request=JSON.parse(body);calls.push(request.op);
    return {ok:true,json:async()=>request.op==='list'?{items:[]}:{state:healthy?'completed':'unverified'}};
  };
  const app=mountSettings(installCleanupUI);
  try{
    app.render();await settle();let tree=app.render();
    assert(button(tree,'Review cleanup').props.disabled);
    assert(!button(tree,'Inspect cleanup status').props.disabled);
    healthy=true;button(tree,'Inspect cleanup status').props.onClick();await settle();tree=app.render();
    assert(text(tree).includes('Cleanup completed.'));
    assert(!saved.size);assert(!calls.includes('commit'));assert.equal(calls.filter(op=>op==='status').length,2);
  }finally{app.unmount();}
});
