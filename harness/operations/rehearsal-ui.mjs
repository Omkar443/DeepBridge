export function createRehearsalSection(React,ui){
  const h=React.createElement;
  return {id:'deepbridge-rehearsals',label:'Offline rehearsal',order:80,create:request=>function Rehearsal(){
    const [data,setData]=React.useState(null),[source,setSource]=React.useState('example'),[kind,setKind]=React.useState('malformed_response');
    const [preview,setPreview]=React.useState(null),[reviewed,setReviewed]=React.useState(false),[busy,setBusy]=React.useState(false);
    const [error,setError]=React.useState(''),[notice,setNotice]=React.useState('');
    const [pollError,setPollError]=React.useState('');
    React.useEffect(()=>{let alive=true,timer;async function poll(){try{const value=await request({op:'rehearsals'});if(alive){setData(value);setPollError('');}}
      catch(e){if(alive)setPollError(e.message);}finally{if(alive)timer=setTimeout(poll,1500);}}poll();return()=>{alive=false;clearTimeout(timer);};},[]);
    async function act(op,change,done){setBusy(true);setError('');try{const value=await request({op,change});done?.(value);setData(await request({op:'rehearsals'}));}catch(e){setError(e.message);}finally{setBusy(false);}}
    function provenance(){if(source==='example')return {kind:'example'};const [type,target,id]=source.split(':');return {kind:type,target,id};}
    const receipt=preview&&data?.fixtures.find(f=>f.id===preview.id)?.receipt;
    return ui.section('Offline rehearsal','Reproduce failures locally with sanitized responses in an isolated browser.',
      ui.status(pollError,true),ui.status(error,true),ui.status(notice),!data?ui.empty(pollError?'Local rehearsals are unavailable. Retrying the connection…':'Loading local rehearsals…'):h(React.Fragment,null,
        ui.status(data.storage_warning,true),
        ui.surface('Create a local fixture','Choose a captured source or use a built-in example.',h('div',{className:'db-grid'},ui.field('Fixture source',h('select',{value:source,onChange:e=>setSource(e.target.value)},h('option',{value:'example'},'Built-in local example'),
          ...data.failures.map(row=>h('option',{key:row.id,value:'action:'+row.target+':'+row.id},row.state+' action · '+ui.short(row.id))),
          ...data.evidence.map(row=>h('option',{key:row.id,value:'evidence:'+row.target+':'+row.id},'Captured response · '+ui.short(row.id)+' · '+row.status)))),
        ui.field('Failure class',h('select',{value:kind,onChange:e=>setKind(e.target.value)},...data.cases.map(value=>h('option',{key:value,value},value.replaceAll('_',' ')))))),
        ui.actions(ui.button('Create sanitized fixture',()=>act('create_rehearsal',{case:kind,source:provenance()},value=>{setPreview(value);setReviewed(false);setNotice('Sanitized fixture prepared. Inspect it before running.');}),busy,{tone:'primary'}))),
        preview&&ui.surface('Selected fixture','Inspect the sanitized content before running this rehearsal.',ui.details('Sanitized fixture preview',preview.fixture),
          ui.field('I inspected this sanitized local fixture.',h('input',{type:'checkbox',checked:reviewed,onChange:e=>setReviewed(e.target.checked)})),
          preview.recovery&&ui.status('This fixture cannot run. Review the file hashes before removing only its owned local files.',true),
          ui.actions(ui.button('Run local rehearsal',()=>act('run_rehearsal',{id:preview.id,sha256:preview.sha256},()=>setNotice('Local rehearsal started.')),busy||!reviewed||data.running||preview.recovery,{tone:'primary'}),
            ui.button('Remove local fixture',()=>act('remove_rehearsal',{id:preview.id,sha256:preview.sha256},()=>{setPreview(null);setReviewed(false);setNotice('Local fixture removed.');}),busy||data.running,{tone:'danger'})),
          receipt&&ui.row('Result · '+receipt.state,h('div',null,h('p',null,receipt.observed?.replaceAll('_',' ')||receipt.reason?.replaceAll('_',' ')||'Running isolated browser…'),
            receipt.state==='passed'&&h('p',null,'Expected behavior observed · unmatched HTTP and WebSocket traffic blocked'),ui.details('Rehearsal receipt',receipt)))),
        h('h3',null,'Saved local fixtures'),...data.fixtures.map(row=>ui.row(row.case?.replaceAll('_',' ')||'Fixture unavailable',
          h('small',null,ui.short(row.id)+' · '+(row.source?.kind||row.state)+' · '+(row.receipt?.state||'not run')),
          ui.button('Inspect fixture',()=>act('preview_rehearsal',{id:row.id},value=>{setPreview(value);setReviewed(false);setNotice('');}),busy),row.id)),
        !data.fixtures.length&&ui.empty('No local fixtures yet.'),
        h('details',null,h('summary',null,'Isolation and redaction'),h('p',null,'Captured values, keys, credentials and URLs are replaced. Failure behavior is injected locally; this is a structural reproduction and does not certify a live fix. Original scripts never run. The browser uses no signed-in profile, blocks service workers and has no unmatched network fallback.'))));
  }};
}
