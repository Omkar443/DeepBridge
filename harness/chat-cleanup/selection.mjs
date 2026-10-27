import {parentSession} from '../operations/trace.mjs';

// Subagent sessions belong to their parent. Ordinary forks own their copied history.
export function selectChats(ids,stored,archivedIds,limit=50) {
  if(!Array.isArray(ids)||!ids.length||ids.length>limit||new Set(ids).size!==ids.length)
    throw Error('Select 1–50 archived chats.');
  const archived=new Set(archivedIds),headers=new Map(stored.map(item=>[item.header.id,item.header]));
  for(const id of ids) if(!headers.has(id)||!archived.has(id)) throw Error('Only archived chats can be cleaned.');
  const selected=new Set(ids);
  let changed=true;
  while(changed) {
    changed=false;
    for(const header of headers.values()) {
      if(header.origin!=='subagent'||!selected.has(parentSession(header))||selected.has(header.id)) continue;
      selected.add(header.id);changed=true;
      if(selected.size>limit) throw Error('Selected chats and their owned subagent sessions exceed 50. Select fewer parent chats.');
    }
  }
  const children=[...selected].filter(id=>!ids.includes(id)).sort();
  return {headers:[...ids,...children].map(id=>structuredClone(headers.get(id))),
    children:children.map(id=>({id,project:headers.get(id).cwd}))};
}
