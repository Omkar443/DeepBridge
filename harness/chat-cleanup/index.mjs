import {mkdirSync,readFileSync,writeFileSync,linkSync,unlinkSync,existsSync,openSync,closeSync,fsyncSync,renameSync} from 'node:fs';
import {join} from 'node:path';
import {randomBytes} from 'node:crypto';
import {hash,inventory} from './storage.mjs';
import {metadata,clearLiveCache} from './metadata.mjs';
import {allJobs} from '../operations/activity.mjs';
import {selectChats} from './selection.mjs';

export const name='deepbridge-chat-cleanup';
export const inject=['webServer','connection','sessionPersistence','sessionQuery','workspaceRegistry','agents','jobs','sessions','sessionProjectionCache','storage'];
export function apply(ctx,config) {
  if(!/^http:\/\/127\.0\.0\.1:\d+$/.test(config.gateway)) throw Error('Cleanup requires the owned gateway.');
  mkdirSync(config.stateRoot,{recursive:true,mode:0o700});
  const plans=new Map();let committing=false;
  const requestFile=join(config.stateRoot,'request.json');
  function receipt(id,value) {
    const target=join(config.stateRoot,id+'.json'),temporary=target+'.'+randomBytes(8).toString('hex');
    const fd=openSync(temporary,'wx',0o600);
    try{writeFileSync(fd,JSON.stringify({id,...value}));fsyncSync(fd);}finally{closeSync(fd);}
    try{renameSync(temporary,target);}finally{if(existsSync(temporary))unlinkSync(temporary);}
  }
  ctx.on('agent/pre-step',(_event,next)=>{
    if(existsSync(requestFile)) throw Error('Chat cleanup is reconnecting Harness. Retry after it completes.');
    return next();
  });
  const idle=()=> {
    if(ctx.agents.list().some(a=>a.status!=='idle'||a.inbox.nextTurn.length||a.inbox.nextStep.length) ||
      allJobs(ctx).some(j=>['running','stopping'].includes(j.status)))
      throw Error('Agents, queued prompts or background jobs are active. Retry after they finish.');
  };
  async function gateway(operation,body) {
    let response;
    try{response=await fetch(config.gateway+'/internal/chat-cleanup/'+operation,{
      method:'POST',redirect:'error',headers:{'Content-Type':'application/json',
        Authorization:'Bearer '+(process.env.SEEKBRIDGE_API_KEY||'')},
      body:JSON.stringify(body),signal:AbortSignal.timeout(10000)});}catch{
      throw Error(operation==='preview'?'The Windows gateway is unavailable. Reconnect DeepBridge and preview again. No deletion was submitted.':
        'Gateway cleanup response was interrupted. Inspect the saved receipt before retrying.');
    }
    if(!response.ok) throw Error(operation==='preview'?'Gateway cleanup preview is unavailable. No deletion was submitted. Reconnect DeepBridge and preview again.':
      'Gateway cleanup was not confirmed. Inspect the saved receipt before retrying.');
    return response.json();
  }
  async function catalog() {
    const stored=await ctx.sessionPersistence.list();
    const archived=new Set(ctx.workspaceRegistry.archivedSessionIds);
    const rows=[];
    for(const item of stored) if(archived.has(item.header.id)) {
      const title=await ctx.sessionQuery.readTitle(item.header.id);
      rows.push({id:item.header.id,title:title?.title||item.header.id,project:item.header.cwd,
        bytes:item.sizeBytes??0});
    }
    return {stored,rows};
  }
  async function dispatch(body) {
    if(body.op==='admission') {
      const pending=JSON.parse(readFileSync(requestFile,'utf8'));
      if(pending.id!==body.id) throw Error('Cleanup ownership changed.');
      idle();return {idle:true};
    }
    if(body.op==='list') return {items:(await catalog()).rows};
    if(body.op==='status') {
      if(!/^[a-f0-9]{32}$/.test(body.id||'')) throw Error('Invalid cleanup receipt.');
      const path=join(config.stateRoot,body.id+'.json');
      return existsSync(path)?JSON.parse(readFileSync(path,'utf8')):{state:'pending'};
    }
    if(body.op==='preview') {
      idle();
      if(committing||existsSync(requestFile)) throw Error('A cleanup is already pending.');
      if(!['cache','delete'].includes(body.mode)||!Array.isArray(body.ids)||body.ids.length<1||body.ids.length>50||new Set(body.ids).size!==body.ids.length)
        throw Error('Select 1–50 archived chats and a cleanup mode.');
      await ctx.sessionPersistence.flush();
      const {stored,rows}=await catalog();
      const selection=selectChats(body.ids,stored,rows.map(r=>r.id));
      const {headers}=selection;
      for(const header of headers) {
        const live=ctx.sessions.get(header.id);if(live)await ctx.sessionProjectionCache.write(live);
      }
      const local=inventory(config,headers,stored.map(s=>s.header));
      local.metadata=await metadata(config.storageRoot,headers.map(h=>h.id));
      if(body.mode==='delete'&&local.blockers.length) throw Error(local.blockers.join(' '));
      const identities=[...new Set(headers.flatMap(h=>[
        hash(JSON.stringify([hash(h.cwd),h.id])),hash(JSON.stringify([h.cwd,h.id]))]))];
      const remote=await gateway('preview',{identities,mode:body.mode});
      const now=Date.now();for(const [id,plan] of plans) if(plan.expires<now) plans.delete(id);
      if(plans.size>=32) throw Error('Too many previews; wait for their expiry.');
      const id=randomBytes(16).toString('hex');
      const value={id,mode:body.mode,requestedIds:body.ids,headers,local,remote,expires:now+240000};
      plans.set(id,value);
      return {id,mode:body.mode,chats:headers.length,includedSubagents:selection.children,files:body.mode==='delete'?local.files:[],
        cacheFiles:remote.files,bytes:remote.bytes+(body.mode==='delete'?local.files.reduce((n,f)=>n+f.bytes,0):0),
        archivedEvents:body.mode==='delete'?local.archives.reduce((n,a)=>n+a.events,0):0,
        referencedRecords:body.mode==='delete'?local.archives.reduce((n,a)=>n+(a.referencedRecords||0),0):0,
        cacheRecords:local.metadata,
        protectedProjects:local.protectedPaths,warnings:remote.blocked,
        reconnect:body.mode==='delete'};
    }
    if(body.op==='commit') {
      idle();const plan=plans.get(body.id);
      if(committing||!plan||plan.expires<Date.now()||existsSync(requestFile)) throw Error('Cleanup preview expired or another cleanup is pending.');
      committing=true;
      try {
        const keep=body.keep??[];
        if(!Array.isArray(keep)||keep.some(p=>!plan.local.files.some(f=>f.path===p&&!f.required))) throw Error('Invalid keep selection.');
        await ctx.sessionPersistence.flush();
        const {stored,rows}=await catalog();
        const selection=selectChats(plan.requestedIds,stored,rows.map(r=>r.id));
        if(JSON.stringify(selection.headers)!==JSON.stringify(plan.headers)) throw Error('Chat ownership or archive selection changed; preview again.');
        const fresh=inventory(config,plan.headers,stored.map(s=>s.header));
        fresh.metadata=await metadata(config.storageRoot,plan.headers.map(h=>h.id));
        if(JSON.stringify(fresh)!==JSON.stringify(plan.local)) throw Error('Chat storage changed; preview again.');
        idle();
        if(plan.mode==='cache') {
          receipt(plan.id,{state:'running',mode:'cache'});
          try {
            const result=await gateway('commit',{token:plan.remote.token});
            result.cache_records_removed=await clearLiveCache(ctx,plan.headers.map(h=>h.id));
            receipt(plan.id,{...result,mode:'cache'});plans.delete(body.id);return result;
          }catch(error){
            try{receipt(plan.id,{state:'unverified',mode:'cache',error:'Inspect the cache cleanup receipt before another cleanup.'});}catch{}
            throw error;
          }
        }
        const request={version:1,id:plan.id,mode:plan.mode,headers:plan.headers,
          inventory:plan.local,keep,gatewayToken:plan.remote.token,createdAt:Date.now()};
        const temporary=requestFile+'.'+plan.id;
        const fd=openSync(temporary,'wx',0o600);
        try{writeFileSync(fd,JSON.stringify(request));fsyncSync(fd);}finally{closeSync(fd);}
        try{linkSync(temporary,requestFile);}finally{unlinkSync(temporary);}
        plans.delete(body.id);
        return {state:'pending',id:plan.id};
      } finally {committing=false;}
    }
    throw Error('Unknown cleanup operation.');
  }
  ctx.effect(()=>ctx.webServer.register({kind:'exact',path:'/api/deepbridge-cleanup',handler:async(req,res)=>{
    res.setHeader('Cache-Control','no-store');res.setHeader('Content-Type','application/json');
    const denied=ctx.connection.requestRejection(req);
    if(denied!==undefined){res.writeHead(denied);res.end('{}');return;}
    if(req.method!=='POST'||!/^application\/json(?:;|$)/i.test(req.headers['content-type']||'')) {
      res.writeHead(405);res.end('{}');return;
    }
    let body;
    try {
      let raw='';for await(const chunk of req){raw+=chunk;if(Buffer.byteLength(raw)>32768)throw Error('Cleanup request too large.');}
      body=JSON.parse(raw);const result=await dispatch(body);res.end(JSON.stringify(result));
    } catch(error){res.writeHead(409);res.end(JSON.stringify({error:error.message==='Unexpected end of JSON input'?'Invalid cleanup request.':String(error.message).slice(0,400),
      ...(body?.op==='commit'&&plans.has(body.id)&&!existsSync(requestFile)&&!existsSync(join(config.stateRoot,body.id+'.json'))?{accepted:false}:{})}));}
  }}));
}
