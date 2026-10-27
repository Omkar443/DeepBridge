// Public native storage APIs; cache records are keyed by exact chat identity.
import {JsonStorageBackend} from '@deepseek-ai/dsh-storage-json';
import {descriptorOf} from '@deepseek-ai/dsh-storage-domain';
import {projectionCacheDomainSpec} from '@deepseek-ai/dsh-session-projection-cache';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

export async function metadata(root,ids,expected=null,remove=false) {
  const backend=new JsonStorageBackend(root);let unit;
  try {
    unit=await backend.kv.open(descriptorOf(projectionCacheDomainSpec));
    const contents=await unit.loadAll(),entries=[];
    for(const table of Object.keys(projectionCacheDomainSpec.tables)) for(const key of ids) {
      const value=contents.tables[table]?.[key];if(value===undefined)continue;
      const text=JSON.stringify(value);
      entries.push({table,key,sha256:createHash('sha256').update(text).digest('hex'),bytes:Buffer.byteLength(text)});
    }
    if(expected!==null&&JSON.stringify(entries)!==JSON.stringify(expected)) throw Error('Projection cache changed after preview; chat retained.');
    if(remove)for(const entry of entries)await unit.deleteRecord(entry.table,entry.key);
    return entries;
  } finally {await unit?.close();await backend.close();}
}
export async function clearLiveCache(ctx,ids) {
  const domain=ctx.storage.domain.get(descriptorOf(projectionCacheDomainSpec).name) ||
    await ctx.storage.domain.open(projectionCacheDomainSpec);let removed=0;
  for(const table of Object.keys(projectionCacheDomainSpec.tables)) for(const id of ids)
    if(await domain.table(table).delete(id))removed++;
  return removed;
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href) {
  const request=JSON.parse(readFileSync(process.argv[2],'utf8'));
  await metadata(process.argv[3],request.headers.map(h=>h.id),request.inventory.metadata,process.argv[4]==='delete');
  process.stdout.write('{"state":"completed"}\n');
}
