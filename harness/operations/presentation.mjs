export function installOperationsUI(ctx,React) {
  const h=React.createElement;
  async function request(body) {
    const response=await fetch('/api/deepbridge-operations',{method:'POST',credentials:'same-origin',
      headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:AbortSignal.timeout(20000)});
    const value=await response.json();if(!response.ok)throw Error(value.error||'Operations unavailable.');return value;
  }
  const seconds=value=>Math.floor(value||0)+'s';
  function Panel() {
    const [open,setOpen]=React.useState(false),[data,setData]=React.useState(null),[error,setError]=React.useState('');
    const dialog=React.useRef(null);
    const [tab,setTab]=React.useState('activity'),[notice,setNotice]=React.useState(''),[acting,setActing]=React.useState(false);
    async function action(body){setActing(true);setNotice('');try{const value=await request(body);setNotice(value.state||'Requested');}
      catch(e){setNotice(e.message);}finally{setActing(false);}}
    const [recovery,setRecovery]=React.useState(null),[inspected,setInspected]=React.useState(null),[confirm,setConfirm]=React.useState(false);
    React.useEffect(()=>{
      if(!open||tab!=='recovery')return;let alive=true,timer;
      async function poll(){try{const value=await request({op:'recovery'});if(alive)setRecovery(value);}
        catch(e){if(alive)setNotice(e.message);}finally{if(alive)timer=setTimeout(poll,4000);}}
      poll();return()=>{alive=false;clearTimeout(timer);};
    },[open,tab]);
    async function inspect(item){setConfirm(false);try{const value=await request({op:'recover',action:{operation:'inspect',target:item.target,action_id:item.action_id}});setInspected(value);}
      catch(e){setNotice(e.message);}}
    function openChat(id){ctx.sessions.open(id);setOpen(false);}
    React.useEffect(()=>{if(open&&!dialog.current.open)dialog.current.showModal();if(!open&&dialog.current.open)dialog.current.close();},[open]);
    React.useEffect(()=>{
      if(!open)return;let alive=true,timer;
      async function poll(){try{const value=await request({op:'snapshot'});if(alive){setData(value);setError('');}}
        catch(e){if(alive)setError(e.message+' Displayed data may be stale.');}
        finally{if(alive)timer=setTimeout(poll,2000);}}
      poll();return()=>{alive=false;clearTimeout(timer);};
    },[open]);
    const card=(title,children,key=title)=>h('section',{key,style:{padding:12,border:'1px solid #8885',borderRadius:10,margin:'10px 0'}},h('strong',null,title),children);
    return h(React.Fragment,null,h('button',{type:'button','aria-label':'Harness operations',onClick:()=>setOpen(true),style:{padding:10,cursor:'pointer'}},'Operations'),
      h('dialog',{ref:dialog,onCancel:()=>setOpen(false),'aria-label':'Harness operations',style:{width:'min(900px,92vw)',maxHeight:'88vh',padding:24,borderRadius:16,
        background:'var(--dsw-alias-bg-base,#fff)',color:'var(--dsw-alias-label-primary,#222)',border:'1px solid #8886'}},
        h('h2',null,'Harness operations'),h('p',null,'Live status · refreshes every 2 seconds while open'),
        h('nav',{'aria-label':'Operations views'},...['activity','updates','recovery'].map(value=>h('button',{key:value,type:'button',onClick:()=>setTab(value),'aria-pressed':tab===value,style:{padding:10,marginRight:8}},value==='activity'?'Activity':value==='updates'?'Safe updates':'Recovery workbench'))),
        notice&&h('p',{role:'status'},notice),error&&h('p',{role:'alert'},error),!data?h('p',null,'Loading activity…'):tab==='updates'?h('div',null,
          h('h3',null,'Safe update coordinator'),
          h('p',null,'Running version: '+(data.update.running||'unavailable')),
          h('p',null,'Native plugins code version: '+(data.native.version||'unavailable')),
          h('p',null,'Files on disk: '+(data.update.disk||'unavailable')),
          h('p',null,'State: '+data.update.state+(data.update.pending?' · Activation queued; waiting for all jobs to be idle.':'')),
          data.update.result&&h('p',null,'Last activation: '+data.update.result.state),
          h('p',null,'Staging validates an immutable code snapshot. Activation reconnects Harness after agents, background jobs, requests and target actions finish.'),
          h('button',{type:'button',disabled:acting||['validating','unavailable','baseline_unavailable'].includes(data.update.state)||data.update.pending,onClick:()=>action({op:'stage'})},'Stage and validate'),
          h('button',{type:'button',disabled:acting||data.update.state!=='validated'||data.update.pending,onClick:()=>action({op:'queue_update',candidate:data.update.candidate})},'Activate when idle'),
          h('button',{type:'button',disabled:acting||!data.update.pending,onClick:()=>action({op:'cancel_update'})},'Cancel pending update')):tab==='recovery'?h('div',null,
          h('h3',null,'Recovery workbench'),h('p',null,'Inspection does not resend prompts or target writes. Opening a chat lets you review its history and continue explicitly.'),
          h('button',{type:'button',disabled:acting,onClick:()=>action({op:'recover',action:{operation:'provider_focus'}})},'Show provider login window'),
          !recovery?h('p',null,'Loading receipts…'):h('div',null,
            recovery.checkpoint_error&&h('p',{role:'alert'},'Some checkpoints need inspection. Originals remain preserved.'),
            h('h4',null,'Conversation continuity'),...recovery.continuity.map(item=>{
              const chat=recovery.chats.find(s=>s.session_key===item.session_key);
              return card(chat?.id||item.session_key,h('div',null,
                h('p',null,'Confirmed turns: '+item.confirmed_turns+' · Last receipt: '+(item.last_confirmed_receipt?'available':'not established')),
                h('p',null,item.pending_submission?'Submission outcome uncertain: inspect the existing conversation before continuing.':'Open the existing chat to resume.'),
                chat?.last_action?.receipt&&h('p',null,'Last confirmed tool: '+chat.last_action.tool+' · Receipt '+chat.last_action.receipt.seq+' · Trace '+(chat.last_action.trace_id||'not established')),
                chat&&h('button',{type:'button',onClick:()=>openChat(chat.id)},'Inspect chat')),item.session_key);
            }),
            h('h4',null,'Interrupted gateway requests'),...recovery.interrupted_requests.map(item=>card(item.trace_id,h('p',null,item.state+' · Inspect the existing conversation; no automatic resubmission.'),item.id)),
            h('h4',null,'Target action receipts'),...recovery.actions.map(item=>card(item.action_id,
              h('div',null,item.state+' · '+item.next_step,h('button',{type:'button',onClick:()=>inspect(item)},'Inspect receipt')),item.target+item.action_id)),
            inspected&&card('Inspected action receipt',h('div',null,h('pre',{style:{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}},JSON.stringify(inspected,null,2)),
              inspected.can_recheck&&h('div',null,h('label',null,h('input',{type:'checkbox',checked:confirm,onChange:e=>setConfirm(e.target.checked)}),' Send one scoped GET recheck for this receipt'),
                h('button',{type:'button',disabled:acting||!confirm,onClick:()=>{setConfirm(false);action({op:'recover',action:{operation:'recheck',target:inspected.target,action_id:inspected.action_id,fingerprint:inspected.fingerprint}});}},'Recheck confirmed GET')))),
            h('h4',null,'Target login sessions'),...recovery.targets.map(item=>card(item.id,h('div',null,item.login_state+' · '+item.next_step,
              item.login_state==='pending'&&h('button',{type:'button',disabled:acting,onClick:()=>{
                if(window.confirm('Have you finished normal login in this target browser? This does not verify authentication or replay requests.'))
                  action({op:'recover',action:{operation:'complete_login',target:item.id,login_id:item.login_id}});
              }},'I completed target login')),item.id)))):h('div',null,
          h('p',null,'Gateway: '+data.gateway.state+' · Active browser workers: '+(data.gateway.active_workers??'unknown')+' · Queued requests: '+(data.gateway.queued_requests??'unknown')),
          h('h3',null,'Agents and child agents'),...data.native.sessions.map(s=>card(s.id,
            h('div',null,h('div',null,s.state+' · '+seconds(s.elapsed_seconds)+' · Queued prompts: '+s.queued_prompts),
              s.parent&&h('div',null,'Parent: '+s.parent),s.wait_reason&&h('div',null,'Waiting: '+s.wait_reason),
              h('small',null,'Trace: '+s.trace_id),s.recovery&&h('div',null,'Recovery: '+s.recovery.reason+' · Trace '+s.recovery.trace_id),...s.tools.map(t=>h('div',{key:t.seq},t.tool+' · '+t.state+' · Receipt '+(t.receipt?.seq??'pending')+' · Trace '+t.trace_id))),s.id)),
          h('h3',null,'Background jobs'),...data.native.jobs.map(j=>card(j.kind,h('div',null,j.id+' · '+j.state+' · '+seconds(j.elapsed_seconds)+' · Owner '+(j.owner||'unowned')+' · Trace '+(j.trace_id||'not established')),j.id)),
          h('h3',null,'Browser workers'),...(data.gateway.workers||[]).map(w=>card(w.id,h('div',null,w.state+' · '+w.submission+(w.wait_reason?' · '+w.wait_reason:'')),w.id)),
          h('h3',null,'Recent gateway requests'),...(data.gateway.requests||[]).slice(-20).reverse().map(r=>card(r.trace_id,h('div',null,r.state+' · '+seconds(r.elapsed_seconds)+' · '+r.wait_reason),r.id))),
        h('button',{type:'button',onClick:()=>setOpen(false),style:{marginTop:16,padding:10}},'Close')));
  }
  ctx.slots.inject('sidebar.footer.action',()=>ctx.slots.register({name:'sidebar.footer.action',id:'deepbridge-operations',order:70},Panel));
}
