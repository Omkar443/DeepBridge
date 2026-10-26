import {writeFileSync,existsSync} from 'node:fs';
import {join} from 'node:path';
import {createUserMessage} from '@deepseek-ai/dsh-llm';
export const inject=['agents','sessions','connection','webServer','workspaceRegistry','sessionController'];
export function apply(ctx,config) {
  let handle;
  const timer=setInterval(async()=>{
    if (!existsSync(join(config.work,'stop.json'))) return;
    clearInterval(timer);await handle?.dispose();process.kill(process.pid,'SIGINT');
  },100);
  ctx.on('dispose',()=>clearInterval(timer));
  (async()=>{
    await ctx.get('loader').await();
    const workspace=await ctx.workspaceRegistry.create(config.work,'Recovery fixture workspace');
    handle=await ctx.agents.create({sessionId:'recovery-ui-fixture',meta:{cwd:config.work,title:'Recovery UI fixture'}});
    const session=handle.agent.session;
    session.append('user/message',createUserMessage({content:[{type:'text',text:'Recovery UI fixture'}],source:{kind:'user'}}),{surfaceOp:'append'});
    session.append('deepbridge/recovery',{reason:'waiting_verification',attempt:1});
    session.append('deepbridge/recovery',{reason:'invalid_tool_response',attempt:2});
    session.append('deepbridge/recovery',{reason:'context_transfer_part',attempt:512});
    session.append('deepbridge/recovery',{reason:'context_transfer_activate',attempt:513});
    await ctx.sessions.flush(session);
    await workspace.attachSession(session.id);
    await ctx.sessionController.rename({sessionId:session.id,title:'Recovery UI fixture'});
    writeFileSync(join(config.work,'metadata.json'),JSON.stringify({
      url:ctx.connection.authenticatedUrl(`http://127.0.0.1:${ctx.webServer.port}/`),sessionId:session.id}));
  })().catch(error=>{writeFileSync(join(config.work,'failure.json'),JSON.stringify({error:String(error.message)}));process.kill(process.pid,'SIGTERM');});
}
