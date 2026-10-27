// Pinned SDK extension: retain its exact ordered disposal capability per session.
import AgentLoop from '@deepseek-ai/dsh-agent-loop';

export default class CleanupAgentLoop extends AgentLoop {
  constructor(ctx,config) {
    super(ctx,config);
    ctx.on('agent/disposed',({agent})=>this.cleanupState().handles.delete(agent.id));
  }
  cleanupState() {return this.cleanupLifecycle??={handles:new Map(),setups:0,blocked:false};}
  async admission(operation) {
    const state=this.cleanupState();
    if(state.blocked)throw Error('Chat cleanup is in progress. Retry after it completes.');
    state.setups++;
    try{return await operation();}finally{state.setups--;}
  }
  create(...args) {return this.admission(()=>super.create(...args));}
  createAgent(...args) {return this.admission(()=>super.createAgent(...args));}
  resumeWith(...args) {return this.admission(()=>super.resumeWith(...args));}
  prepare(...args) {
    const prepared=super.prepare(...args),state=this.cleanupState(),id=args[1];
    const original=prepared.publish;
    prepared.publish=(...values)=>{
      const handle=original(...values);state.handles.set(id,handle);return handle;
    };
    return prepared;
  }
  beginCleanup(ids) {
    const state=this.cleanupState();
    if(state.blocked||state.setups)throw Error('Session setup is active; preview cleanup again after it finishes.');
    for(const id of ids)if(this.runtime.ctx.sessions.get(id)&&!state.handles.has(id))
      throw Error('Session disposal ownership is unavailable; chat retained.');
    state.blocked=true;
    return ()=>{state.blocked=false;};
  }
  async retireSessions(ids) {
    const state=this.cleanupState();
    if(!state.blocked)throw Error('Cleanup admission is missing.');
    // Children dispose before parents; parent scope teardown may dispose children too.
    for(const id of [...ids].reverse()) {
      const handle=state.handles.get(id);
      if(handle){await handle.dispose();state.handles.delete(id);}
      if(this.runtime.ctx.sessions.get(id)||this.runtime.ctx.agents.get(id))
        throw Error('Session did not release its live owner; chat retained.');
    }
  }
}
