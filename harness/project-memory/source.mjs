import {readFile, realpath, stat} from 'node:fs/promises';
import {resolve, relative, isAbsolute} from 'node:path';
import {createHash} from 'node:crypto';

export async function exactSource(args, cwd) {
  if (typeof args.path !== 'string' || !args.path || !cwd) throw new Error('An owning workspace and source path are required.');
  const offset=args.offset ?? 0, limit=args.limit ?? 48000;
  if (!Number.isSafeInteger(offset) || offset<0 || !Number.isSafeInteger(limit) || limit<1 || limit>96000)
    throw new Error('Use a nonnegative Unicode offset and limit 1..96000.');
  const root=await realpath(cwd), path=await realpath(resolve(root,args.path));
  const name=relative(root,path);
  if (!name || name==='..' || name.startsWith('../') || name.startsWith('..\\') || isAbsolute(name))
    throw new Error('Exact source reads must remain inside the owning workspace.');
  const before=await stat(path);
  if (!before.isFile() || before.size>64*1024*1024) throw new Error('Source exceeds the 64 MiB bounded read; nothing was clipped.');
  const raw=await readFile(path);
  const after=await stat(path);
  if (before.size!==after.size || before.mtimeMs!==after.mtimeMs || raw.length!==after.size)
    throw new Error('Source changed during capture; read it again before relying on this page.');
  const sha256=createHash('sha256').update(raw).digest('hex');
  if (args.sha256 && args.sha256!==sha256) throw new Error('Source changed between pages; restart this exact read.');
  let totalChars=0; const selected=[];
  for (const character of new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(raw)) {
    if (totalChars>=offset && totalChars<offset+limit) selected.push(character);
    totalChars++;
  }
  if (offset>totalChars) throw new Error('Offset is beyond the exact source.');
  return {path:name,sha256,totalChars,totalBytes:raw.length,offset,
    text:selected.join(''),
    nextOffset:offset+limit<totalChars ? offset+limit : null,
    view_complete:offset===0 && offset+limit>=totalChars,
    original_available:true,unit:'Unicode codepoints'};
}
