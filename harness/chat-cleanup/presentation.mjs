export function installCleanupUI(ctx,React,ui) {
  const h=React.createElement;
  async function request(body) {
    const response=await fetch('/api/deepbridge-cleanup',{method:'POST',credentials:'same-origin',
      headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:AbortSignal.timeout(20000)});
    const value=await response.json();if(!response.ok){const error=Error(value.error||'Cleanup is unavailable.');error.accepted=value.accepted;throw error;}return value;
  }
  const size=n=>n>=1024**2?(n/1024**2).toFixed(1)+' MiB':(n/1024).toFixed(1)+' KiB';
  function Cleanup({close}) {
    const [items,setItems]=React.useState([]),[ids,setIds]=React.useState([]);
    const [mode,setMode]=React.useState('delete'),[plan,setPlan]=React.useState(null),[keep,setKeep]=React.useState([]);
    const [approved,setApproved]=React.useState(false),[busy,setBusy]=React.useState(false);
    const [error,setError]=React.useState(''),[result,setResult]=React.useState(null);
    const [pending,setPending]=React.useState(null);
    const [loaded,setLoaded]=React.useState(false);
    const mounted=React.useRef(true);
    React.useEffect(()=>{mounted.current=true;return ()=>{mounted.current=false;};},[]);
    async function load() {
      setBusy(true);setError('');setLoaded(false);setItems([]);setIds([]);
      try{const value=await request({op:'list'});setItems(value.items);setLoaded(true);}
      catch(e){setError(e.message);}finally{if(mounted.current)setBusy(false);}
    }
    async function preview() {
      setBusy(true);setError('');setApproved(false);setKeep([]);setResult(null);
      try{setPlan(await request({op:'preview',ids,mode}));}
      catch(e){setError(e.message);}finally{if(mounted.current)setBusy(false);}
    }
    async function follow(id) {
      const deadline=Date.now()+180000;
      while(mounted.current&&Date.now()<deadline) {
        try {
          const value=await request({op:'status',id});
          if(value.state==='unverified') {
            setBusy(false);setPlan(null);setError('Cleanup outcome is unverified. Retain receipt '+id+' and inspect it before another cleanup.');return;
          }
          if(!['pending','running'].includes(value.state)) {
            setResult(value);setBusy(false);setPlan(null);setIds([]);setPending(null);
            sessionStorage.removeItem('deepbridge-cleanup-pending');await load();return;
          }
        } catch { /* A confirmed deletion briefly reconnects the native host. */ }
        await new Promise(resolve=>setTimeout(resolve,1500));
      }
      if(mounted.current){setBusy(false);setError('Cleanup status is unverified. Reopen cleanup to inspect receipt '+id+'. Do not submit deletion again.');}
    }
    React.useEffect(()=>{
      const id=sessionStorage.getItem('deepbridge-cleanup-pending');
      if(/^[a-f0-9]{32}$/.test(id||'')){setPending(id);setBusy(true);follow(id);}else load();
    },[]);
    async function commit() {
      setBusy(true);setError('');const selected=plan;
      try {
        sessionStorage.setItem('deepbridge-cleanup-pending',selected.id);setPending(selected.id);
        setPlan(null);setApproved(false);
        const value=await request({op:'commit',id:selected.id,keep});
        if(value.state==='pending') {
          await follow(selected.id);
        } else {setPending(null);sessionStorage.removeItem('deepbridge-cleanup-pending');setResult(value);setBusy(false);await load();}
      } catch(e){
        if(sessionStorage.getItem('deepbridge-cleanup-pending')===selected.id&&e.accepted!==false) {
          setError('Cleanup response was interrupted. Inspecting the saved receipt; do not submit deletion again.');await follow(selected.id);
        } else {setPending(null);sessionStorage.removeItem('deepbridge-cleanup-pending');setError(e.message+' Preview again before retrying.');setBusy(false);}
        setApproved(false);
      }
    }
    const toggle=(values,value,set)=>set(values.includes(value)?values.filter(v=>v!==value):[...values,value]);
    const button=ui.button;
    return ui.section('Chat cleanup','Delete archived chats, their temporary files and saved context. Project directories and files stay protected.',
        error&&h('p',{role:'alert',style:{color:'#ba3030'}},error),
        result&&h('div',{role:'status'},result.state==='completed'?
          'Cleanup completed. '+(result.chats_removed?result.chats_removed+' chat(s) and their saved context deleted. ':'')+size(result.bytes_removed||0)+' removed.'+(result.compaction_pending?' Database compaction is pending.':''):
          'Cleanup did not finish: '+(result.error||'Inspect its receipt before retrying.'),
          result.kept_files?.length?h('p',null,'Kept outputs: '+result.kept_files.join(', ')):null),
        busy&&h('p',{role:'status'},plan?.reconnect?'Waiting for idle cleanup and Harness reconnect…':'Loading…'),
        !plan&&h('div',null,
          h('label',null,'Action ',h('select',{value:mode,disabled:busy,onChange:e=>setMode(e.target.value)},
            h('option',{value:'delete'},'Delete chat and temporary data'),h('option',{value:'cache'},'Clear temporary data; keep chat'))),
          h('p',null,'Archive a chat from its menu first, then select it here. Up to 50 chats per cleanup.'),
          h('p',null,'Archiving keeps a chat in this list. Deletion requires Preview cleanup, confirmation, then Delete permanently.'),
          !loaded&&!busy?h('p',null,'Archived chat listing is unavailable. Refresh after resolving the error.'):null,
          loaded&&!items.length&&!busy?h('p',null,'No archived chats to clean.'):null,
          ...items.map(item=>h('label',{key:item.id,style:{display:'block',padding:'10px 0',borderBottom:'1px solid #8883'}},
            h('input',{type:'checkbox',checked:ids.includes(item.id),disabled:busy||(!ids.includes(item.id)&&ids.length>=50),
              onChange:()=>toggle(ids,item.id,setIds)}),' ',item.title,' · ',size(item.bytes),
            h('small',{style:{display:'block',marginLeft:22}},item.project))),
          h('div',{style:{marginTop:16,display:'flex',gap:8}},button('Preview cleanup',preview,busy||!loaded||!!pending||!ids.length),button('Refresh',load,busy),
            pending&&button('Inspect cleanup status',()=>{setBusy(true);follow(pending);},busy))),
        plan&&h('div',null,
          h('p',null,plan.chats+' selected chat(s); '+size(plan.bytes)+' in removable files. '+plan.archivedEvents+' archive events.'),
          plan.reconnect&&h('p',null,'Permanent deletion briefly reconnects Harness. All agents, queued prompts and background jobs must be idle.'),
          h('details',null,h('summary',null,'Protected project folders'),...plan.protectedProjects.map(p=>h('div',{key:p},p))),
          plan.includedSubagents?.length>0&&h('details',{open:true},h('summary',null,'Owned subagent sessions included'),
            ...plan.includedSubagents.map(item=>h('div',{key:item.id,style:{overflowWrap:'anywhere'}},item.id+' · '+item.project))),
          h('h3',null,'Files included in cleanup'),
          ...plan.files.map(file=>h('label',{key:file.path,style:{display:'block',padding:4,overflowWrap:'anywhere'}},
            !file.required?h('input',{type:'checkbox',checked:keep.includes(file.path),disabled:busy,
              onChange:()=>toggle(keep,file.path,setKeep)}):null,
            !file.required?' Keep output: ':'Conversation data: ',file.path,' · ',size(file.bytes))),
          ...plan.cacheFiles.map(file=>h('div',{key:file.name,style:{overflowWrap:'anywhere',padding:4}},'Temporary data: ',file.name,' · ',size(file.bytes))),
          ...(plan.cacheRecords||[]).map(file=>h('div',{key:file.table+file.key,style:{padding:4}},'Chat projection cache: ',file.key,' · ',size(file.bytes))),
          ...(plan.warnings||[]).map((text,i)=>h('p',{key:i},text)),
          plan.referencedRecords>0&&h('p',{role:'status'},plan.referencedRecords+' other memory record(s) reference this context. Their citations will show that the source chat was deleted.'),
          h('p',null,'Chat history, archived context, checkpoints and multipart continuation memory will be deleted. Outputs selected to keep move to private kept-output storage.'),
          h('p',null,'Shared attachments and files outside managed chat storage are retained.'),
          h('label',{style:{display:'block',margin:'16px 0'}},h('input',{type:'checkbox',checked:approved,disabled:busy,onChange:e=>setApproved(e.target.checked)}),
            plan.mode==='delete'?(plan.includedSubagents?.length?' I confirm permanent deletion of the selected archived chats and listed subagent sessions.':' I confirm permanent deletion of the selected archived chats.'):' I confirm removal of the previewed temporary data.'),
          h('div',{style:{display:'flex',gap:8}},button(plan.mode==='delete'?'Delete permanently':'Clear temporary data',commit,busy||!approved),
            button('Back',()=>{setPlan(null);setApproved(false);},busy))),
        h('div',{className:'db-actions'},button('Done',close)));
  }
  ctx.slots.inject('settings.section',()=>ctx.slots.register({name:'settings.section',
    id:'deepbridge-chat-cleanup',label:()=> 'Chat cleanup',order:90},Cleanup));
}
