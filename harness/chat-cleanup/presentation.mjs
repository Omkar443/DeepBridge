export function installCleanupUI(ctx,React) {
  const h=React.createElement;
  async function request(body) {
    const response=await fetch('/api/deepbridge-cleanup',{method:'POST',credentials:'same-origin',
      headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:AbortSignal.timeout(20000)});
    const value=await response.json();if(!response.ok)throw Error(value.error||'Cleanup is unavailable.');return value;
  }
  const size=n=>n>=1024**2?(n/1024**2).toFixed(1)+' MiB':(n/1024).toFixed(1)+' KiB';
  function Cleanup() {
    const [open,setOpen]=React.useState(false),[items,setItems]=React.useState([]),[ids,setIds]=React.useState([]);
    const [mode,setMode]=React.useState('delete'),[plan,setPlan]=React.useState(null),[keep,setKeep]=React.useState([]);
    const [approved,setApproved]=React.useState(false),[busy,setBusy]=React.useState(false);
    const [error,setError]=React.useState(''),[result,setResult]=React.useState(null);
    const dialog=React.useRef(null), mounted=React.useRef(true);
    React.useEffect(()=>{mounted.current=true;return ()=>{mounted.current=false;};},[]);
    React.useEffect(()=>{
      if(open&&!dialog.current.open)dialog.current.showModal();
      if(!open&&dialog.current.open)dialog.current.close();
    },[open]);
    async function load() {
      setBusy(true);setError('');
      try{const value=await request({op:'list'});setItems(value.items);}
      catch(e){setError(e.message);}finally{if(mounted.current)setBusy(false);}
    }
    async function launch() {setOpen(true);setPlan(null);setResult(null);setIds([]);await load();}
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
          if(!['pending','running'].includes(value.state)) {
            setResult(value);setBusy(false);setPlan(null);setIds([]);
            sessionStorage.removeItem('deepbridge-cleanup-pending');await load();return;
          }
        } catch { /* A confirmed deletion briefly reconnects the native host. */ }
        await new Promise(resolve=>setTimeout(resolve,1500));
      }
      if(mounted.current){setBusy(false);setError('Cleanup status is unverified. Reopen cleanup to inspect receipt '+id+'. Do not submit deletion again.');}
    }
    React.useEffect(()=>{
      const id=sessionStorage.getItem('deepbridge-cleanup-pending');
      if(/^[a-f0-9]{32}$/.test(id||'')){setOpen(true);setBusy(true);follow(id);}
    },[]);
    async function commit() {
      setBusy(true);setError('');
      try {
        const value=await request({op:'commit',id:plan.id,keep});
        if(value.state==='pending') {
          sessionStorage.setItem('deepbridge-cleanup-pending',value.id);await follow(value.id);
        } else {setResult(value);setPlan(null);setBusy(false);await load();}
      } catch(e){setError(e.message+' Preview again before retrying.');setBusy(false);setApproved(false);}
    }
    const toggle=(values,value,set)=>set(values.includes(value)?values.filter(v=>v!==value):[...values,value]);
    const button=(text,onClick,disabled=false)=>h('button',{type:'button',onClick,disabled,
      style:{padding:'8px 12px',border:'1px solid #8886',borderRadius:8,cursor:disabled?'default':'pointer'}},text);
    return h(React.Fragment,null,
      h('button',{type:'button',onClick:launch,title:'Archived chat cleanup',
        'aria-label':'Archived chat cleanup',style:{padding:'10px',cursor:'pointer'}},'Chat cleanup'),
      h('dialog',{ref:dialog,onCancel:()=>setOpen(false),'aria-labelledby':'cleanup-title',
        style:{width:'min(760px,90vw)',maxHeight:'85vh',padding:24,border:'1px solid #8886',
          borderRadius:16,background:'var(--dsw-alias-bg-base,#fff)',color:'var(--dsw-alias-label-primary,#222)'}},
        h('h2',{id:'cleanup-title',style:{marginTop:0}},'Archived chat cleanup'),
        h('p',null,'Project folders, source files and shared login profiles stay protected.'),
        error&&h('p',{role:'alert',style:{color:'#ba3030'}},error),
        result&&h('div',{role:'status'},result.state==='completed'?
          'Cleanup completed. '+size(result.bytes_removed||0)+' removed.'+(result.compaction_pending?' Database compaction is pending.':''):
          'Cleanup did not finish: '+(result.error||'Inspect its receipt before retrying.'),
          result.kept_files?.length?h('p',null,'Kept outputs: '+result.kept_files.join(', ')):null),
        busy&&h('p',{role:'status'},plan?.reconnect?'Waiting for idle cleanup and Harness reconnect…':'Loading…'),
        !plan&&h('div',null,
          h('label',null,'Action ',h('select',{value:mode,disabled:busy,onChange:e=>setMode(e.target.value)},
            h('option',{value:'delete'},'Delete chat and temporary data'),h('option',{value:'cache'},'Clear temporary data; keep chat'))),
          h('p',null,'Archive a chat from its menu first, then select it here. Up to 50 chats per cleanup.'),
          !items.length&&!busy?h('p',null,'No archived chats to clean.'):null,
          ...items.map(item=>h('label',{key:item.id,style:{display:'block',padding:'10px 0',borderBottom:'1px solid #8883'}},
            h('input',{type:'checkbox',checked:ids.includes(item.id),disabled:busy||(!ids.includes(item.id)&&ids.length>=50),
              onChange:()=>toggle(ids,item.id,setIds)}),' ',item.title,' · ',size(item.bytes),
            h('small',{style:{display:'block',marginLeft:22}},item.project))),
          h('div',{style:{marginTop:16,display:'flex',gap:8}},button('Preview cleanup',preview,busy||!ids.length),button('Refresh',load,busy))),
        plan&&h('div',null,
          h('p',null,plan.chats+' selected chat(s); '+size(plan.bytes)+' in removable files. '+plan.archivedEvents+' archive events.'),
          plan.reconnect&&h('p',null,'Permanent deletion briefly reconnects Harness. All agents, queued prompts and background jobs must be idle.'),
          h('details',null,h('summary',null,'Protected project folders'),...plan.protectedProjects.map(p=>h('div',{key:p},p))),
          h('h3',null,'Files included in cleanup'),
          ...plan.files.map(file=>h('label',{key:file.path,style:{display:'block',padding:4,overflowWrap:'anywhere'}},
            !file.required?h('input',{type:'checkbox',checked:keep.includes(file.path),disabled:busy,
              onChange:()=>toggle(keep,file.path,setKeep)}):null,
            !file.required?' Keep output: ':'Conversation data: ',file.path,' · ',size(file.bytes))),
          ...plan.cacheFiles.map(file=>h('div',{key:file.name,style:{overflowWrap:'anywhere',padding:4}},'Temporary data: ',file.name,' · ',size(file.bytes))),
          ...(plan.cacheRecords||[]).map(file=>h('div',{key:file.table+file.key,style:{padding:4}},'Chat projection cache: ',file.key,' · ',size(file.bytes))),
          ...(plan.warnings||[]).map((text,i)=>h('p',{key:i},text)),
          h('p',null,'Outputs selected to keep move to private kept-output storage. Shared evidence that another chat needs blocks permanent deletion.'),
          h('p',null,'Shared attachments and files outside managed chat storage are retained.'),
          h('label',{style:{display:'block',margin:'16px 0'}},h('input',{type:'checkbox',checked:approved,disabled:busy,onChange:e=>setApproved(e.target.checked)}),
            plan.mode==='delete'?' I confirm permanent deletion of the selected archived chats.':' I confirm removal of the previewed temporary data.'),
          h('div',{style:{display:'flex',gap:8}},button(plan.mode==='delete'?'Delete permanently':'Clear temporary data',commit,busy||!approved),
            button('Back',()=>{setPlan(null);setApproved(false);},busy))),
        h('div',{style:{marginTop:20}},button('Close',()=>setOpen(false)))));
  }
  ctx.slots.inject('sidebar.footer.action',()=>ctx.slots.register({name:'sidebar.footer.action',
    id:'deepbridge-chat-cleanup',order:80},Cleanup));
}
