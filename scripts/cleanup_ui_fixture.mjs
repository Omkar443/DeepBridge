import {existsSync,writeFileSync,mkdirSync} from 'node:fs';
import {join} from 'node:path';
import {createUserMessage} from '@deepseek-ai/dsh-llm';
import {projectKey} from '../harness/chat-cleanup/storage.mjs';
import {ProjectStore} from '../harness/project-memory/store.mjs';
export const inject=['agents','sessions','connection','webServer','workspaceRegistry','sessionController','clientModules'];
export function apply(ctx,config) {
  const handles=[];
  const timer=setInterval(async()=>{
    if(!existsSync(join(config.report,'stop.json')))return;
    clearInterval(timer);for(const handle of handles)await handle.dispose();process.kill(process.pid,'SIGINT');
  },100);
  ctx.on('dispose',()=>clearInterval(timer));
  (async()=>{
    await ctx.get('loader').await();
    if(!existsSync(join(config.work,'initialized'))) {
      const workspace=await ctx.workspaceRegistry.create(config.project,'Cleanup fixture project');
      const store=new ProjectStore(config.archiveRoot,config.project);
      for(const suffix of ['A','B']) {
        const id='cleanup-fixture-'+suffix;
        const handle=await ctx.agents.create({sessionId:id,meta:{cwd:config.project}});handles.push(handle);
        handle.agent.session.append('user/message',createUserMessage({content:[{type:'text',text:'Synthetic cleanup fixture '+suffix}],source:{kind:'user'}}),{surfaceOp:'append'});
        handle.agent.session.append('deepbridge/recovery',{reason:'waiting_login',attempt:1});
        await workspace.attachSession(id);
        await ctx.sessionController.rename({sessionId:id,title:'Archived cleanup fixture '+suffix});
        await ctx.sessions.flush(handle.agent.session);
        store.archive(handle.agent.session);
        await ctx.workspaceRegistry.archiveSession(id);
        if(suffix==='A')writeFileSync(join(config.home,'sessions',projectKey(config.project),id,'result.txt'),'kept fixture output');
      }
      writeFileSync(join(config.work,'initialized'),'ready');
      store.close();
    }
    writeFileSync(join(config.report,'metadata.json'),JSON.stringify({url:ctx.connection.authenticatedUrl(`http://127.0.0.1:${ctx.webServer.port}/`)}));
    writeFileSync(join(config.report,'client-graph.json'),JSON.stringify(ctx.clientModules.graph()));
  })().catch(error=>{writeFileSync(join(config.report,'failure.json'),JSON.stringify({error:String(error.message)}));process.kill(process.pid,'SIGTERM');});
}
