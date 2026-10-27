import {writeFileSync,existsSync} from 'node:fs';
import {join} from 'node:path';
import {createUserMessage} from '@deepseek-ai/dsh-llm';
export const inject=['agents','sessions','workspaceRegistry','sessionController','connection','webServer','clientModules'];
export function apply(ctx,config) {
  const handles=[];
  const timer=setInterval(async()=>{
    if(!existsSync(join(config.report,'stop.json')))return;
    clearInterval(timer);for(const handle of handles)await handle.dispose();process.kill(process.pid,'SIGINT');
  },100);
  ctx.on('dispose',()=>clearInterval(timer));
  (async()=>{
    await ctx.get('loader').await();
    const workspace=await ctx.workspaceRegistry.create(config.project,'Security workspace');
    for(const [id,title] of [['brand-api','API access review'],['brand-auth','Authentication flow'],['brand-repo','Repository audit']]) {
      const handle=await ctx.agents.create({sessionId:id,meta:{cwd:config.project}});handles.push(handle);
      handle.agent.session.append('turn/start',{turn:1});
      handle.agent.session.append('user/message',createUserMessage({content:[{type:'text',text:'Review the API access rules using the two test accounts. Keep the evidence linked to this workspace.'}],source:{kind:'user'}}),{surfaceOp:'append'});
      handle.agent.session.append('turn/end',{turn:1,reason:{kind:'completed'}});
      await workspace.attachSession(id);await ctx.sessionController.rename({sessionId:id,title});await ctx.sessions.flush(handle.agent.session);
    }
    writeFileSync(join(config.report,'metadata.json'),JSON.stringify({url:ctx.connection.authenticatedUrl(`http://127.0.0.1:${ctx.webServer.port}/`)}));
    writeFileSync(join(config.report,'client-graph.json'),JSON.stringify(ctx.clientModules.graph()));
  })().catch(error=>{writeFileSync(join(config.report,'failure.json'),JSON.stringify({error:String(error.message)}));process.kill(process.pid,'SIGTERM');});
}
