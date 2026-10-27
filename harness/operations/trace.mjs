import {createHash} from 'node:crypto';
export const hash=value=>createHash('sha256').update(value).digest('hex');
// Current SDK metadata plus older persisted headers, normalized in one place.
export const parentSession=header=>header?.parentSession??header?.parentSessionId??null;
const turnIndexes=new WeakMap();
export function turnStart(session,through=session.seq) {
  const end=Math.max(0,Math.min(through,session.seq));
  let index=turnIndexes.get(session);
  if(!index||index.next>session.seq){index={next:0,starts:[]};turnIndexes.set(session,index);}
  // The canonical log is immutable and append-only. Index once, then only new
  // events; retain boundaries rather than repeatedly scanning/truncating history.
  for(let i=index.next;i<end;i++)if(session.eventAt(i)?.type==='turn/start')
    index.starts.push({seq:i,time:session.eventAt(i).time});
  index.next=Math.max(index.next,end);
  let low=0,high=index.starts.length;
  while(low<high){const mid=(low+high)>>>1;if(index.starts[mid].seq<end)low=mid+1;else high=mid;}
  return index.starts[low-1]??null;
}
export function turnTrace(session,through=session.seq) {
  const start=turnStart(session,through);
  return hash(session.id+'\0'+(start?start.seq:'idle')).slice(0,32);
}
export function turnTraceAtTime(session,time){
  turnStart(session);
  const start=turnIndexes.get(session).starts.findLast(event=>event.time<=time);
  return start?hash(session.id+'\0'+start.seq).slice(0,32):null;
}
export function namespace(session) {
  return hash(JSON.stringify([hash(session.header.cwd||''),session.id]));
}
