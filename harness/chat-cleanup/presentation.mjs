export function installCleanupUI(ctx,React,ui,restore=async()=>true) {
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
    const [query,setQuery]=React.useState('');
    const [recovering,setRecovering]=React.useState(false),[reloadRequired,setReloadRequired]=React.useState(false);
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
            let context;try{context=JSON.parse(sessionStorage.getItem('deepbridge-cleanup-context')||'null');}catch{}
            if(value.state==='completed'&&(value.mode??context?.mode)==='delete') {
              setRecovering(true);
              const ready=await restore(Array.isArray(context?.ids)?context.ids:[],()=>mounted.current,{reconnect:value.reconnect});
              if(!mounted.current)return;
              if(!ready){
                setResult(value);setBusy(false);setPlan(null);setRecovering(false);setReloadRequired(true);
                setError('Chat deletion completed. Restoring the Harness live connection; no deletion will be submitted again.');
                if(sessionStorage.getItem('deepbridge-cleanup-reloaded')!==id){
                  sessionStorage.setItem('deepbridge-cleanup-reloaded',id);window.location.reload();
                }
                return;
              }
              setRecovering(false);setReloadRequired(false);
            }
            setResult(value);setBusy(false);setPlan(null);setIds([]);setPending(null);
            sessionStorage.removeItem('deepbridge-cleanup-context');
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
        sessionStorage.setItem('deepbridge-cleanup-context',JSON.stringify({mode:selected.mode,ids:[...ids,...(selected.includedSubagents||[]).map(item=>item.id)]}));
        setPlan(null);setApproved(false);
        const value=await request({op:'commit',id:selected.id,keep});
        if(value.state==='pending') {
          await follow(selected.id);
        } else {setPending(null);sessionStorage.removeItem('deepbridge-cleanup-pending');sessionStorage.removeItem('deepbridge-cleanup-context');setResult(value);setBusy(false);await load();}
      } catch(e){
        if(sessionStorage.getItem('deepbridge-cleanup-pending')===selected.id&&e.accepted!==false) {
          setError('Cleanup response was interrupted. Inspecting the saved receipt; do not submit deletion again.');await follow(selected.id);
        } else {setPending(null);sessionStorage.removeItem('deepbridge-cleanup-pending');sessionStorage.removeItem('deepbridge-cleanup-context');setError(e.message+' Preview again before retrying.');setBusy(false);}
        setApproved(false);
      }
    }
    const toggle=(values,value,set)=>set(values.includes(value)?values.filter(v=>v!==value):[...values,value]);
    const button=ui.button;
    const shown=items.filter(item=>(item.title+' '+item.project).toLowerCase().includes(query.toLowerCase()));
    const selected=items.filter(item=>ids.includes(item.id));
    const required=plan?.files.filter(file=>file.required)||[],outputs=plan?.files.filter(file=>!file.required)||[];
    return ui.section('Chat cleanup','Remove archived chats and their saved context. Your project files stay protected.',
        ui.protected('Project files protected'),ui.status(error,true),
        result&&ui.status(result.state==='completed'?
          'Cleanup completed. '+(result.chats_removed?result.chats_removed+' chat(s) and their saved context deleted. ':'')+size(result.bytes_removed||0)+' removed.'+(result.compaction_pending?' Database compaction is pending.':''):
          'Cleanup did not finish: '+(result.error||'Inspect its receipt before retrying.'),result.state!=='completed'),
        result?.kept_files?.length>0&&ui.details('Kept output locations',result.kept_files),
        busy&&ui.status(recovering?'Chat deleted. Refreshing the chat list…':pending?'Cleaning the selected chat and its saved context…':'Loading…'),
        reloadRequired&&button('Reload Harness view',()=>window.location.reload(),false),
        !plan&&h('div',null,
          h('div',{className:'db-toolbar'},ui.field('Action',h('select',{value:mode,disabled:busy,onChange:e=>setMode(e.target.value)},
            h('option',{value:'delete'},'Delete chat and temporary data'),h('option',{value:'cache'},'Clear temporary data; keep chat'))),button('Refresh',load,busy)),
          h('div',{className:'db-toolbar'},ui.field('Find archived chats',h('input',{type:'search',value:query,placeholder:'Search archived chats',disabled:busy,onChange:e=>setQuery(e.target.value)})),
            loaded&&h('small',null,shown.length+' archived chat'+(shown.length===1?'':'s'))),
          !loaded&&!busy?ui.empty('Archived chat listing is unavailable. Refresh after resolving the error.'):null,
          loaded&&!items.length&&!busy?ui.empty('No archived chats to clean.'):null,
          loaded&&items.length>0&&shown.length===0&&ui.empty('No archived chats match your search.'),
          shown.length>0&&h('div',{className:'db-list-heading'},h('span',null,'Chat'),h('span',null,'Size')),
          ...shown.map(item=>h('label',{key:item.id,className:'db-chat','data-selected':ids.includes(item.id)},
            h('input',{type:'checkbox',checked:ids.includes(item.id),disabled:busy||(!ids.includes(item.id)&&ids.length>=50),
              onChange:()=>toggle(ids,item.id,setIds)}),h('span',{className:'db-chat-main'},h('strong',null,item.title),
              h('small',{title:item.project},ui.path(item.project))),h('span',{className:'db-chat-size'},size(item.bytes)))),
          ui.surface(mode==='delete'?'What will be removed':'What will be cleared',mode==='delete'?
            'Chat history, owned temporary files and saved continuation context.':'Completed temporary transfers and projection caches. Chat history and saved context are kept.',
            h('details',null,h('summary',null,'View cleanup details'),h('p',null,'Archive a chat from its menu first, then select it here. Up to 50 chats per cleanup.'),
              h('p',null,'Review the exact files and confirm before permanent deletion. Owned subagent sessions are included in the preview.'))),
          h('p',{className:'db-hint'},'Shared files and project folders are kept.'),
          ui.footer(h(React.Fragment,null,ids.length+' chat'+(ids.length===1?'':'s')+' selected',h('small',null,size(selected.reduce((n,item)=>n+item.bytes,0))+' in conversation data')),
            pending&&button('Inspect cleanup status',()=>{setBusy(true);follow(pending);},busy),button('Done',close),
            button('Review cleanup',preview,busy||!loaded||!!pending||!ids.length,{tone:'primary'}))),
        plan&&h('div',null,
          ui.surface('Review cleanup',plan.chats+' selected chat'+(plan.chats===1?'':'s')+' · '+size(plan.bytes)+' in removable files',
            h('p',null,plan.mode==='delete'?'Chat history, archived context, checkpoints and multipart continuation memory will be deleted.':'Only the previewed temporary data will be removed.'),
            plan.mode==='delete'&&h('small',null,'Agents and background jobs must be idle. Harness stays connected during deletion.')),
          h('details',null,h('summary',null,'Protected project folders'),...plan.protectedProjects.map(p=>h('div',{key:p},p))),
          plan.includedSubagents?.length>0&&h('details',{open:true},h('summary',null,'Owned subagent sessions included'),
            ...plan.includedSubagents.map(item=>h('div',{key:item.id,className:'db-file'},item.id+' · '+ui.path(item.project)))),
          outputs.length>0&&ui.surface('Outputs to keep','Selected outputs move to private kept-output storage.',...outputs.map(file=>
            ui.field('Keep output: '+file.path.split('/').at(-1),h('input',{key:file.path,title:file.path,type:'checkbox',checked:keep.includes(file.path),disabled:busy,onChange:()=>toggle(keep,file.path,setKeep)})))),
          h('details',null,h('summary',null,'Files and saved context included in cleanup'),
            ...required.map(file=>h('div',{key:file.path,className:'db-file'},h('code',null,file.path),h('small',null,' · '+size(file.bytes)))),
            ...outputs.map(file=>h('div',{key:file.path,className:'db-file'},h('code',null,file.path),h('small',null,' · '+size(file.bytes)))),
            ...plan.cacheFiles.map(file=>h('div',{key:file.name,className:'db-file'},file.name+' · '+size(file.bytes))),
            ...(plan.cacheRecords||[]).map(file=>h('div',{key:file.table+file.key,className:'db-file'},'Projection cache · '+file.key)),
            h('p',null,plan.archivedEvents+' archive events. Shared attachments and files outside managed chat storage are retained.')),
          ...(plan.warnings||[]).map((text,i)=>h('div',{key:i},ui.status(text,true))),
          plan.referencedRecords>0&&ui.status(plan.referencedRecords+' other memory record(s) reference this context. Their citations will show that the source chat was deleted.'),
          ui.footer(h(React.Fragment,null,
            ui.field(plan.mode==='delete'?(plan.includedSubagents?.length?'I confirm permanent deletion of the selected archived chats and listed subagent sessions.':'I confirm permanent deletion of the selected archived chats.'):'I confirm removal of the previewed temporary data.',
              h('input',{type:'checkbox',checked:approved,disabled:busy,onChange:e=>setApproved(e.target.checked)})),
            h('small',null,'Project directories and files stay protected.')),button('Back',()=>{setPlan(null);setApproved(false);},busy),
            button(plan.mode==='delete'?'Delete permanently':'Clear temporary data',commit,busy||!approved,{tone:plan.mode==='delete'?'danger':'primary'}))));
  }
  ctx.slots.inject('settings.section',()=>ctx.slots.register({name:'settings.section',
    id:'deepbridge-chat-cleanup',label:()=> 'Chat cleanup',order:90},Cleanup));
}
