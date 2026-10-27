import {createHash} from 'node:crypto';
import {lstatSync, realpathSync, readdirSync, readFileSync, existsSync} from 'node:fs';
import {isAbsolute, join, relative, resolve, sep} from 'node:path';
import {DatabaseSync} from 'node:sqlite';

export const hash = value => createHash('sha256').update(value).digest('hex');
export function inside(root, path) {
  const rel=relative(resolve(root),resolve(path));
  return rel!=='' && rel!=='..' && !rel.startsWith('..'+sep) && !isAbsolute(rel);
}
export function segment(value) {
  let out='';
  for(let i=0;i<value.length;i++) {
    const ch=value[i], code=value.charCodeAt(i);
    out+=ch!=='~' && /^[A-Za-z0-9._-]$/.test(ch) ? ch : '~'+code.toString(16).toUpperCase().padStart(4,'0');
  }
  if(!out || out==='.' || out==='..') throw Error('Invalid stored session identity.');
  return out;
}
export function projectKey(cwd) {
  if(cwd===undefined) return '_no-cwd';
  let readable='', previous=false;
  for(let i=0;i<cwd.length;i++) {
    const ch=cwd[i];
    if('/\\:'.includes(ch)) {if(!previous) readable+='-';previous=true;}
    else {readable+=ch!=='~' && /^[A-Za-z0-9._-]$/.test(ch) ? ch : '~'+cwd.charCodeAt(i).toString(16).toUpperCase().padStart(4,'0');previous=false;}
  }
  return '--'+(readable.replace(/^-+/,'') || 'root').slice(0,251)+'--';
}
export function filesBelow(root, directory, protectedPaths=[]) {
  if(realpathSync(root)!==resolve(root)) throw Error('Linked storage root is retained.');
  if(!inside(root,directory)) throw Error('Cleanup path escaped managed storage.');
  const files=[];
  function visit(path) {
    const stat=lstatSync(path);
    if(stat.isSymbolicLink()) throw Error('Linked storage is retained; cleanup requires review.');
    const actual=realpathSync(path);
    // A home-directory project commonly contains ~/.dsh. Its registered private
    // session store is still eligible, while projects inside that store are not.
    if(!inside(realpathSync(root),actual) || protectedPaths.some(p=>
      (actual===p || inside(p,actual)) && !inside(p,realpathSync(root))))
      throw Error('Cleanup would touch a protected project path.');
    if(stat.isDirectory()) for(const entry of readdirSync(path)) visit(join(path,entry));
    else {
      if(!stat.isFile() || stat.nlink!==1 || files.length>=10000 || stat.size>256*1024**2)
        throw Error('Unsupported or oversized storage requires explicit review.');
      files.push({path:relative(root,path),bytes:stat.size,sha256:hash(readFileSync(path)),
        required:/^(session\.lock|session(?:\.v[1-9]\d*)?\.jsonl(?:\.zstd)?)$/.test(relative(directory,path))});
    }
  }
  if(existsSync(directory)) visit(directory);
  return files.sort((a,b)=>a.path.localeCompare(b.path,'en'));
}
export function archiveInventory(root, cwd, selected) {
  const path=join(root,hash(cwd),'project.sqlite');
  if(!existsSync(path)) return {project:hash(cwd),digest:null,events:0,bytes:0,blockers:[]};
  if(lstatSync(path).isSymbolicLink() || realpathSync(path)!==resolve(path)) throw Error('Linked archive storage is retained.');
  const db=new DatabaseSync(path,{readOnly:true});
  try {
    const digest=createHash('sha256'), blockers=[];let count=0,bytes=0,seen=0;
    for(const row of db.prepare('SELECT session,seq,json,sha256 FROM events ORDER BY session,seq').iterate()) {
      if(++seen>200000) throw Error('Archive exceeds bounded cleanup scan.');
      if(selected.has(row.session)) {
        digest.update(row.session+'\0'+row.seq+'\0'+row.sha256+'\n');count++;bytes+=Buffer.byteLength(row.json);
      } else if([...selected].some(id=>row.json.includes(id))) blockers.push('Another chat references this chat’s archived evidence.');
    }
    for(const row of db.prepare('SELECT id,revision,json FROM records ORDER BY id').iterate()) {
      digest.update(row.id+'\0'+row.revision+'\0'+row.json+'\n');
      if(![...selected].some(id=>row.id==='checkpoint/'+id || row.id==='manifest/'+id) &&
          [...selected].some(id=>row.json.includes(id))) blockers.push('A retained project record references this chat’s evidence.');
    }
    return {project:hash(cwd),digest:digest.digest('hex'),events:count,bytes,blockers:[...new Set(blockers)]};
  } finally {db.close();}
}
export function inventory(config, headers, allHeaders) {
  const selected=new Set(headers.map(h=>h.id));
  const protectedPaths=[...new Set(allHeaders.map(h=>h.cwd).filter(Boolean).map(p=>{
    try{return realpathSync(p);}catch{return resolve(p);}
  }))];
  const blockers=[];
  for(const header of allHeaders) if(header.parentSessionId && selected.has(header.parentSessionId) && !selected.has(header.id))
    blockers.push('A surviving child chat depends on this chat. Archive and select that child too.');
  const files=[],archives=[];
  for(const header of headers) {
    if(!header.cwd) throw Error('Chat has no project identity; cleanup requires review.');
    const directory=join(config.sessionRoot,projectKey(header.cwd),segment(header.id));
    const found=filesBelow(config.sessionRoot,directory,protectedPaths);
    if(!found.some(f=>f.required && /session(?:\.v[1-9]\d*)?\.jsonl(?:\.zstd)?$/.test(f.path))) throw Error('Stored chat layout changed; original retained.');
    files.push(...found);
  }
  for(const cwd of new Set(headers.map(h=>h.cwd))) {
    const archive=archiveInventory(config.archiveRoot,cwd,selected);
    archives.push(archive);blockers.push(...archive.blockers);
  }
  return {files,archives,blockers:[...new Set(blockers)],protectedPaths};
}
