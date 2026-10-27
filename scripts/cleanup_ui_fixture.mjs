import {existsSync,writeFileSync,mkdirSync} from 'node:fs';
import {join} from 'node:path';
import {createUserMessage} from '@deepseek-ai/dsh-llm';
import {projectKey} from '../harness/chat-cleanup/storage.mjs';
import {ProjectStore} from '../harness/project-memory/store.mjs';
export const inject=['agents','sessions','connection','webServer','workspaceRegistry','sessionController','clientModules','jobs'];
export function apply(ctx,config) {
  const handles=[];
  let child,job;
  ctx.effect(()=>ctx.jobs.attachController('offline-verification'));
  ctx.effect(()=>ctx.webServer.register({kind:'exact',path:'/api/cleanup-fixture-jobs',handler:async(req,res)=>{
    const denied=ctx.connection.requestRejection(req);if(denied!==undefined){res.writeHead(denied);res.end('{}');return;}
    res.setHeader('Content-Type','application/json');
    if(req.method!=='POST'){res.writeHead(409);res.end('{}');return;}
    let raw='';for await(const chunk of req){raw+=chunk;if(raw.length>1024)throw Error('Fixture request too large');}
    const {op}=JSON.parse(raw);
    if(op==='start'&&!job){
      if(!child){
        const parent=await ctx.agents.create({sessionId:'activity-parent',meta:{cwd:config.project}});handles.push(parent);
        const offspring=await ctx.agents.create({sessionId:'activity-child',parentAgent:parent.agent,
          meta:{cwd:config.project,parentSession:parent.agent.session.id,origin:'subagent'}});handles.push(offspring);child=offspring.agent;
      }
      let finish;const done=new Promise(resolve=>finish=resolve);
      job=ctx.jobs.start({kind:'bash',label:'Disposable child job',owner:child,
        run:()=>({done,cancel:()=>finish({status:'killed',output:''})})});
    }else if(op==='stop'&&job){ctx.jobs.kill(job,child,'fixture verified');await ctx.jobs.wait(job,5000,child);job=null;}
    res.end(JSON.stringify({job,pid:process.pid}));
  }}));
  const timer=setInterval(async()=>{
    if(!existsSync(join(config.report,'stop.json')))return;
    clearInterval(timer);
    if(!ctx.sessions.get('cleanup-fixture-A')) {
      const old=handles.find(handle=>handle.agent.id==='cleanup-fixture-D');await old?.dispose();
      const resumed=await ctx.agents.resume({resumeSessionId:'cleanup-fixture-D'});handles.push(resumed);
      const session=resumed.agent.session;
      const preserved=session.header.parentSession==='cleanup-fixture-A'&&Array.from({length:session.seq},(_,i)=>session.eventAt(i))
        .some(e=>JSON.stringify(e.data).includes('Synthetic cleanup fixture A'));
      const store=new ProjectStore(config.archiveRoot,config.project);store.archive(session);store.close();
      writeFileSync(join(config.report,'child-resume.json'),JSON.stringify({seeded_child_resumed_without_parent:preserved}));
    }
    for(const handle of handles)await handle.dispose();process.kill(process.pid,'SIGINT');
  },100);
  ctx.on('dispose',()=>clearInterval(timer));
  (async()=>{
    await ctx.get('loader').await();
    if(!existsSync(join(config.work,'initialized'))) {
      const workspace=await ctx.workspaceRegistry.create(config.project,'Cleanup fixture project');
      let parent;
      for(const suffix of ['A','B','C','D','E']) {
        const project=suffix==='C'?join(config.project,'second-project'):config.project;
        mkdirSync(project,{recursive:true});
        if(suffix==='C')writeFileSync(join(project,'main.py'),'PRESERVE_SECOND_PROJECT\n');
        const owner=suffix==='C'?await ctx.workspaceRegistry.create(project,'Shared evidence project'):workspace;
        const store=new ProjectStore(config.archiveRoot,project);
        const id='cleanup-fixture-'+suffix;
        const child=['B','D'].includes(suffix);
        const copied=suffix==='D'?Array.from({length:parent.agent.session.seq},(_,i)=>parent.agent.session.eventAt(i)).find(e=>e.type==='user/message'):null;
        const handle=await ctx.agents.create({sessionId:id,
          meta:{cwd:project,...(child?{parentSession:parent.agent.session.id}:{}),...(copied?{isSeeded:true}:{})},
          ...(copied?{seed:[{...copied,seq:0}],inheritedEventCount:1}:{})});handles.push(handle);
        if(suffix==='A')parent=handle;
        handle.agent.session.append('user/message',createUserMessage({content:[{type:'text',text:'Synthetic cleanup fixture '+suffix}],source:{kind:'user'}}),{surfaceOp:'append'});
        handle.agent.session.append('deepbridge/recovery',{reason:'waiting_login',attempt:1});
        await owner.attachSession(id);
        await ctx.sessionController.rename({sessionId:id,title:suffix==='E'?'Recovery inspect fixture':'Archived cleanup fixture '+suffix});
        await ctx.sessions.flush(handle.agent.session);
        store.archive(handle.agent.session);
        if(suffix==='C')store.db.prepare('INSERT INTO records VALUES(?,?,?)').run('finding/shared',1,JSON.stringify({citations:[{session:id,seq:0}]}));
        if(suffix!=='E')await ctx.workspaceRegistry.archiveSession(id);
        if(suffix==='A')writeFileSync(join(config.home,'sessions',projectKey(config.project),id,'result.txt'),'kept fixture output');
        store.close();
      }
      const owned=await ctx.agents.create({sessionId:'cleanup-owned-subagent',parentAgent:parent.agent,
        meta:{cwd:config.project,parentSession:parent.agent.session.id,origin:'subagent'}});handles.push(owned);
      owned.agent.session.append('user/message',createUserMessage({content:[{type:'text',text:'Owned disposable subagent context'}],source:{kind:'user'}}),{surfaceOp:'append'});
      await ctx.sessions.flush(owned.agent.session);
      const ownedStore=new ProjectStore(config.archiveRoot,config.project);ownedStore.archive(owned.agent.session);ownedStore.close();
      writeFileSync(join(config.work,'initialized'),'ready');
    }else{
      const resumed=await ctx.agents.resume({resumeSessionId:'cleanup-fixture-D'});handles.push(resumed);
      const session=resumed.agent.session;
      const preserved=session.header.parentSession==='cleanup-fixture-A'&&Array.from({length:session.seq},(_,i)=>session.eventAt(i))
        .some(e=>JSON.stringify(e.data).includes('Synthetic cleanup fixture A'));
      const store=new ProjectStore(config.archiveRoot,config.project);store.archive(session);store.close();
      if(!preserved)throw Error('Surviving seeded child lost its independent history');
      writeFileSync(join(config.report,'child-resume.json'),JSON.stringify({seeded_child_resumed_without_parent:preserved}));
    }
    writeFileSync(join(config.report,'metadata.json'),JSON.stringify({url:ctx.connection.authenticatedUrl(`http://127.0.0.1:${ctx.webServer.port}/`)}));
    writeFileSync(join(config.report,'client-graph.json'),JSON.stringify(ctx.clientModules.graph()));
  })().catch(error=>{writeFileSync(join(config.report,'failure.json'),JSON.stringify({error:String(error.message)}));process.kill(process.pid,'SIGTERM');});
}
