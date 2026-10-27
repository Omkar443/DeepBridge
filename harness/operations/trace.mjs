import {createHash} from 'node:crypto';
export const hash=value=>createHash('sha256').update(value).digest('hex');
export function turnTrace(session,through=session.seq) {
  for(let i=Math.min(through,session.seq)-1;i>=0&&i>=through-2000;i--)
    if(session.eventAt(i)?.type==='turn/start')return hash(session.id+'\0'+i).slice(0,32);
  return hash(session.id+'\0idle').slice(0,32);
}
export function namespace(session) {
  return hash(JSON.stringify([hash(session.header.cwd||''),session.id]));
}
