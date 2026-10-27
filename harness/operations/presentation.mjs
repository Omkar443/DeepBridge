export function installOperationsUI(ctx,React,ui,extraSections=[]) {
  const h=React.createElement;
  async function request(body){
    const response=await fetch('/api/deepbridge-operations',{method:'POST',credentials:'same-origin',
      headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:AbortSignal.timeout(20000)});
    const value=await response.json();if(!response.ok)throw Error(value.error||'Operations unavailable.');return value;
  }
  function Panel({close}){
    const [tab,setTab]=React.useState('activity'),[data,setData]=React.useState(null),[error,setError]=React.useState('');
    const [notice,setNotice]=React.useState(''),[busy,setBusy]=React.useState(false),[recovery,setRecovery]=React.useState(null);
    const [snapshotError,setSnapshotError]=React.useState(''),[recoveryError,setRecoveryError]=React.useState('');
    const [inspected,setInspected]=React.useState(null),[confirmed,setConfirmed]=React.useState(false);
    React.useEffect(()=>{
      let alive=true,timer;
      async function poll(){try{const value=await request({op:'snapshot'});if(alive){setData(value);setSnapshotError('');}}
        catch(e){if(alive)setSnapshotError(e.message+' Displayed status may be stale.');}
        finally{if(alive)timer=setTimeout(poll,2000);}}
      poll();return()=>{alive=false;clearTimeout(timer);};
    },[]);
    React.useEffect(()=>{
      if(tab!=='recovery')return;let alive=true,timer;
      async function poll(){try{const value=await request({op:'recovery'});if(alive){setRecovery(value);setRecoveryError('');}}
        catch(e){if(alive)setRecoveryError(e.message+' Recovery receipts are unavailable or stale.');}finally{if(alive)timer=setTimeout(poll,4000);}}
      poll();return()=>{alive=false;clearTimeout(timer);};
    },[tab]);
    async function action(body){setBusy(true);setNotice('');setError('');try{const value=await request(body);setNotice(value.state?.replaceAll('_',' ')||'Done');return value;}
      catch(e){setError(e.message);}finally{setBusy(false);}}
    async function inspect(item){setConfirmed(false);const value=await action({op:'recover',action:{operation:'inspect',target:item.target,action_id:item.action_id}});if(value)setInspected(value);}
    function activity(){return h(React.Fragment,null,
      ui.status('Gateway '+data.gateway.state),
      h('div',{className:'db-metrics'},ui.metric('Active workers',data.gateway.active_workers),ui.metric('Queued requests',data.gateway.queued_requests)),
      h('h3',null,'Agents'),...data.native.sessions.map(s=>ui.row('Agent '+ui.short(s.id),
        h('div',null,h('p',null,s.state+' · '+Math.floor(s.elapsed_seconds||0)+'s'+(s.parent?' · Child agent':'')),
          s.queued_prompts>0&&h('small',null,s.queued_prompts+' queued prompts'),s.wait_reason&&h('p',null,'Waiting: '+s.wait_reason.replaceAll('_',' ')),
          ui.details('Trace and tool receipts',{session:s.id,parent:s.parent,trace_id:s.trace_id,tools:s.tools,recovery:s.recovery})),ui.badge(s.state),s.id)),
      !data.native.sessions.length&&ui.empty('No loaded agents.'),
      h('h3',null,'Background jobs'),...[...data.native.jobs,...(data.gateway.background_jobs||[])].map(j=>ui.row(j.kind,h('p',null,j.state+' · '+Math.floor(j.elapsed_seconds||0)+'s'),ui.details('Job details',j),j.id)),
      !data.native.jobs.length&&!(data.gateway.background_jobs||[]).length&&ui.empty('No background jobs.'),
      h('h3',null,'Browser workers'),...(data.gateway.workers||[]).map(w=>ui.row(w.id,h('p',null,w.state+' · '+(w.wait_reason||w.submission).replaceAll('_',' ')),null,w.id)),
      ui.details('Recent request traces',(data.gateway.requests||[]).slice(-20).reverse()));}
    function updates(){return h(React.Fragment,null,ui.surface('Installed versions','Compare the running services with the reviewed files on disk.',
      ui.row('Running version',h('code',{title:data.update.running},ui.short(data.update.running)),ui.badge(data.update.state)),
      ui.row('Files on disk',h('code',{title:data.update.disk},ui.short(data.update.disk)),data.update.update_available?ui.badge('Update available'):null),
      ui.row('Native plugins',h('code',{title:data.native.version},ui.short(data.native.version)))),
      data.update.pending&&ui.status('Activation queued. Waiting for agents, jobs and requests to finish.'),
      data.update.result&&ui.status('Last activation: '+data.update.result.state.replaceAll('_',' ')),
      h('p',{className:'db-muted'},'Validate a source snapshot, then reconnect only when all managed work is idle.'),
      ui.actions(ui.button('Stage and validate',()=>action({op:'stage'}),busy||['validating','unavailable','baseline_unavailable'].includes(data.update.state)||data.update.pending,{tone:data.update.state==='validated'?'secondary':'primary'}),
        ui.button('Activate when idle',()=>action({op:'queue_update',candidate:data.update.candidate}),busy||data.update.state!=='validated'||data.update.pending,{tone:'primary'}),
        data.update.pending&&ui.button('Cancel pending update',()=>action({op:'cancel_update'}),busy)),
      ui.details('Version details',{running:data.update.running,disk:data.update.disk,native:data.native.version,result:data.update.result}));}
    function recover(){if(!recovery)return ui.empty(recoveryError?'Recovery receipts are unavailable. Retrying…':'Loading receipts…');return h(React.Fragment,null,
      ui.actions(ui.button('Show provider login window',()=>action({op:'recover',action:{operation:'provider_focus'}}),busy)),
      recovery.checkpoint_error&&ui.status('Some checkpoints need inspection. Originals are preserved.',true),
      h('h3',null,'Conversation continuity'),...recovery.continuity.map(item=>{
        const chat=recovery.chats.find(s=>s.session_key===item.session_key);
        return ui.row('Chat '+ui.short(chat?.id||item.session_key),h('div',null,
          h('p',null,item.pending_submission?'Uncertain submission · inspect the existing chat':item.confirmed_turns+' confirmed turns'),
          chat?.archived&&h('p',{className:'db-muted'},'Archived chat. Saved receipts remain available for inspection.'),
          chat?.origin==='subagent'&&h('p',{className:'db-muted'},'Owned subagent context. Inspect it through the parent chat.'),
          chat?.last_action?.receipt&&ui.details('Last confirmed tool receipt',chat.last_action)),
          chat&&!chat.archived&&chat.origin!=='subagent'&&ui.button('Inspect chat',()=>{ctx.uiWorkspace.openSession(chat.id);close();}),item.session_key);
      }),
      h('h3',null,'Action receipts'),...recovery.actions.map(item=>ui.row(ui.short(item.action_id),h('p',null,item.state+' · '+item.next_step.replaceAll('_',' ')),ui.button('Inspect receipt',()=>inspect(item),busy),item.target+item.action_id)),
      !recovery.actions.length&&ui.empty('No captured target actions.'),
      inspected&&ui.surface('Inspected action receipt','Review the receipt before taking another action.',ui.details('Receipt metadata',inspected),
        inspected.can_recheck&&h('div',null,ui.field('Send one scoped GET recheck for this receipt',h('input',{type:'checkbox',checked:confirmed,onChange:e=>setConfirmed(e.target.checked)})),
          ui.button('Recheck confirmed GET',()=>{setConfirmed(false);action({op:'recover',action:{operation:'recheck',target:inspected.target,action_id:inspected.action_id,fingerprint:inspected.fingerprint}});},busy||!confirmed,{tone:'primary'}))),
      h('h3',null,'Target login sessions'),...recovery.targets.map(item=>ui.row(ui.short(item.id),h('p',null,item.login_state),
        item.login_state==='pending'&&ui.button('I completed target login',()=>{
          if(window.confirm('Have you finished normal login in this target browser?'))action({op:'recover',action:{operation:'complete_login',target:item.id,login_id:item.login_id}});
        },busy),item.id)),
      recovery.interrupted_requests.length>0&&ui.details('Interrupted requests',recovery.interrupted_requests));}
    const tabs=h('div',{className:'db-tabs',role:'tablist','aria-label':'DeepBridge views'},...[
      ['activity','Activity'],['updates','Updates'],['recovery','Recovery']].map(([id,label])=>ui.button(label,()=>{setTab(id);setError('');},false,{key:id,role:'tab','aria-selected':tab===id})));
    return ui.section('DeepBridge','Manage activity, updates and interrupted work.',tabs,ui.status(snapshotError,true),tab==='recovery'&&ui.status(recoveryError,true),ui.status(error,true),ui.status(notice),
      !data?ui.empty('Loading status…'):tab==='activity'?activity():tab==='updates'?updates():recover());
  }
  const sections=[{id:'deepbridge',label:'DeepBridge',order:40,component:Panel},...extraSections.map(section=>({...section,component:section.create(request)}))];
  for(const section of sections)ctx.slots.inject('settings.section',()=>ctx.slots.register({name:'settings.section',id:section.id,label:()=>section.label,order:section.order},section.component));
}
