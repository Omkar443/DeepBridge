// Pinned JSONL adapter: classify only our non-surface presentation notices.
// Original log bytes stay unchanged; all other SDK validation remains fail-closed.
import JsonlPersistence from '@deepseek-ai/dsh-session-persistence-jsonl';
import {SESSION_FORMAT_VERSION} from '@deepseek-ai/dsh-session';
import {assertStoredId,validateStoredEvents,SessionPersistenceCorruptionError,SessionPersistenceNotFoundError} from '@deepseek-ai/dsh-session-persistence';
import {zstdCompressSync,constants} from 'node:zlib';
import {recoveryNotice} from './notices.mjs';

export function classifyRecovery(event) {
  if(event.type!=='deepbridge/recovery')return event;
  const notice=recoveryNotice(event.data);
  if(!notice||Object.keys(event.data).length!==2||event.surfaceOp!==undefined||event.sourceEventSeqs!==undefined)
    throw Error('Unsupported DeepBridge recovery record; original retained.');
  return {...event,ignorable:true};
}

export default class DeepBridgePersistence extends JsonlPersistence {
  cleanupBlocked=new Set();
  async open(id,...args) {
    if(this.cleanupBlocked.has(id))throw new SessionPersistenceNotFoundError(id);
    return super.open(id,...args);
  }
  async create(header,...args) {
    if(this.cleanupBlocked.has(header.id))throw Error('Deleted session cannot be recreated.');
    return super.create(header,...args);
  }
  forgetRetired(ids) {for(const id of ids)this.coldLogMemo.delete(id);}
  async persistBatch(header,events,materialized,inherited) {
    return super.persistBatch(header,events.map(classifyRecovery),materialized,inherited);
  }
  async decodeStoredLog(path,id,buffer,revision,signal) {
    // These pinned hooks retain the SDK's locks, stable reads, compression,
    // torn-tail recovery, format/identity checks and bounded memoization.
    for(const hook of ['readZstdPrefix','assertStoredIdentity','locate','memoizeStoredLog'])
      if(typeof this[hook]!=='function')throw Error('Unsupported Harness persistence layout.');
    signal?.throwIfAborted();
    let parsed;
    try {
      if(this.config.compression!=='none')parsed=await super.readZstdPrefix(buffer,signal);
      else {
        // Reuse the SDK scanner via two checksum-protected in-memory frames.
        // Never translate compressed offsets into an uncompressed file offset.
        const headerEnd=buffer.indexOf(10),end=buffer.lastIndexOf(10)+1;
        if(headerEnd<0)throw Error('Missing session header.');
        const encode=bytes=>zstdCompressSync(bytes,{params:{[constants.ZSTD_c_checksumFlag]:1}});
        const framed=Buffer.concat([encode(buffer.subarray(0,headerEnd+1)),encode(buffer.subarray(headerEnd+1,end))]);
        parsed=await super.readZstdPrefix(framed,signal);
        parsed.tornTruncateTo=end<buffer.length?end:undefined;
        parsed.recoveredTail=[];
      }
      parsed.events=parsed.events.map(classifyRecovery);
      parsed.recoveredTail=parsed.recoveredTail.map(classifyRecovery);
    } catch(error) {
      signal?.throwIfAborted();
      throw new SessionPersistenceCorruptionError('Recovery-compatible session decoding refused; original retained.',{cause:error});
    }
    await this.assertStoredIdentity(path,SESSION_FORMAT_VERSION,parsed.meta,id,signal);
    signal?.throwIfAborted();
    assertStoredId(id,parsed.meta);
    validateStoredEvents(parsed.meta,parsed.events,this.locate(parsed.meta));
    const stored={status:'current',...parsed,events:Object.freeze(parsed.events),eventState:'shared-frozen',revision};
    this.memoizeStoredLog(id,stored);
    return stored;
  }
}
