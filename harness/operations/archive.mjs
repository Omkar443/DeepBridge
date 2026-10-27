import {DatabaseSync} from 'node:sqlite';
import {existsSync,realpathSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {hash} from './trace.mjs';
export function lastConfirmedAction(root,header) {
  if(!root||!header.cwd)return null;
  const path=join(root,hash(header.cwd),'project.sqlite');
  if(!existsSync(path))return null;
  if(realpathSync(path)!==resolve(path))return {state:'archive_unavailable'};
  let db;
  try {
    db=new DatabaseSync(path,{readOnly:true});
    const result=db.prepare(`SELECT seq,json_extract(json,'$.data.message.content[0].toolCallId') AS call_id
      FROM events WHERE session=? AND type='tool/result' ORDER BY seq DESC LIMIT 1`).get(header.id);
    if(!result?.call_id)return null;
    const call=db.prepare(`SELECT seq,json_extract(json,'$.data.name') AS tool FROM events
      WHERE session=? AND type='tool/call' AND json_extract(json,'$.data.callId')=? AND seq<? ORDER BY seq DESC LIMIT 1`)
      .get(header.id,result.call_id,result.seq);
    if(!call)return null;
    const turn=db.prepare("SELECT seq FROM events WHERE session=? AND type='turn/start' AND seq<? ORDER BY seq DESC LIMIT 1").get(header.id,call.seq);
    return {state:'confirmed',tool:/^[\w.:-]{1,100}$/.test(call.tool||'')?call.tool:'tool',
      receipt:{session:header.id,seq:result.seq},trace_id:turn?hash(header.id+'\0'+turn.seq).slice(0,32):null};
  }catch{return {state:'archive_unavailable'};}finally{db?.close();}
}
