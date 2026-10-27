import test from 'node:test';
import assert from 'node:assert/strict';
import {installCleanupUI} from '../harness/chat-cleanup/presentation.mjs';
import {mountSettings,nodes,text,button,settle} from './settings_harness.mjs';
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
    nodes(tree).find(n=>n.type==='input').props.onChange();tree=app.render();
    await button(tree,'Preview cleanup').props.onClick();tree=app.render();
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
    assert(button(tree,'Preview cleanup').props.disabled);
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
    assert(button(tree,'Preview cleanup').props.disabled);
    assert(!button(tree,'Inspect cleanup status').props.disabled);
    healthy=true;button(tree,'Inspect cleanup status').props.onClick();await settle();tree=app.render();
    assert(text(tree).includes('Cleanup completed.'));
    assert(!saved.size);assert(!calls.includes('commit'));assert.equal(calls.filter(op=>op==='status').length,2);
  }finally{app.unmount();}
});
