export function createRetestSection(React,ui){
  const h=React.createElement;
  return {id:'deepbridge-retest',label:'Retest & reports',order:70,create:request=>function Retest(){
    const [data,setData]=React.useState(null),[before,setBefore]=React.useState(''),[after,setAfter]=React.useState('');
    const [mode,setMode]=React.useState('retest'),[proofs,setProofs]=React.useState({}),[comparison,setComparison]=React.useState(null);
    const [outcome,setOutcome]=React.useState('blocked'),[note,setNote]=React.useState(''),[verified,setVerified]=React.useState(false);
    const [selected,setSelected]=React.useState([]),[redactions,setRedactions]=React.useState(''),[preview,setPreview]=React.useState(null),[reviewed,setReviewed]=React.useState(false);
    const [target,setTarget]=React.useState(''),[error,setError]=React.useState(''),[notice,setNotice]=React.useState(''),[busy,setBusy]=React.useState(false);
    const [pollError,setPollError]=React.useState('');
    React.useEffect(()=>{let alive=true,timer;async function poll(){try{const value=await request({op:'retest'});if(alive){setData(value);setPollError('');}}
      catch(e){if(alive)setPollError(e.message);}finally{if(alive)timer=setTimeout(poll,5000);}}poll();return()=>{alive=false;clearTimeout(timer);};},[]);
    const ref=key=>{const item=data.evidence.find(e=>e.id===(key==='before'?before:after));return item?{target:item.target,id:item.id,...proofs[key]}:null;};
    const inputs=()=>({before:ref('before'),after:ref('after'),mode});
    function invalidate(){setComparison(null);setPreview(null);setReviewed(false);setVerified(false);setNotice('');}
    async function act(op,change,done){setBusy(true);setError('');try{const value=await request({op,change});done?.(value);setData(await request({op:'retest'}));}catch(e){setError(e.message);}finally{setBusy(false);}}
    const choose=(label,key,value,set)=>ui.field(label,h('select',{value,disabled:busy,onChange:e=>{set(e.target.value);invalidate();}},h('option',{value:''},'Choose captured evidence'),
      ...data.evidence.map(item=>h('option',{key:item.id,value:item.id},ui.short(item.id)+' · '+item.method+' '+item.path+' · '+item.identity+' · '+item.status))));
    function download(value){const url=URL.createObjectURL(new Blob([JSON.stringify(value.document,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=value.filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);setNotice('Reviewed evidence bundle downloaded.');}
    return ui.section('Retest & reports','Compare captured evidence, record a reviewed outcome and prepare a redacted evidence bundle.',
      ui.status(pollError,true),ui.status(error,true),ui.status(notice),!data?ui.empty(pollError?'Captured evidence is unavailable. Retrying the connection…':'Loading captured evidence…'):h(React.Fragment,null,
        h('details',null,h('summary',null,'Capture a context checkpoint'),h('p',null,'Creates a new evidence context and invalidates prior current coverage. Source hashes and check mappings are carried forward; refresh source snapshots through the audit tools when code changes.'),
          ui.field('Checkpoint target',h('select',{value:target,onChange:e=>setTarget(e.target.value)},h('option',{value:''},'Choose a live target'),...data.targets.map(t=>h('option',{key:t.target,value:t.target},t.origin+' · '+ui.short(t.target))))),
          ui.button('Capture checkpoint',()=>act('retest_checkpoint',{target},()=>{invalidate();setNotice('Context checkpoint captured. Capture new evidence before comparing.');}),busy||!target)),
        !data.evidence.length?ui.empty('Capture responses with the target tools to start a comparison. No target requests are sent by this panel.'):h(React.Fragment,null,
          ui.field('Comparison type',h('select',{value:mode,disabled:busy,onChange:e=>{setMode(e.target.value);invalidate();}},h('option',{value:'retest'},'Retest · same proven actor'),h('option',{value:'identity_comparison'},'Compare different identities'))),
          h('div',{className:'db-grid'},choose('Baseline evidence','before',before,setBefore),choose('Later evidence','after',after,setAfter)),
          h('details',null,h('summary',null,'Account proof for authenticated evidence'),h('p',null,'Use a complete account GET captured in the same snapshot within five minutes of each observation. Labels alone cannot prove identity.'),
            ...['before','after'].map(key=>h('div',{key},ui.field((key==='before'?'Baseline':'Later')+' account proof',h('select',{value:proofs[key]?.proof||'',disabled:busy,onChange:e=>{setProofs({...proofs,[key]:{...proofs[key],proof:e.target.value||undefined}});invalidate();}},h('option',{value:''},'Anonymous or no proof selected'),...data.evidence.filter(e=>e.target===ref(key)?.target).map(e=>h('option',{key:e.id,value:e.id},ui.short(e.id)+' · '+e.path)))),
              ui.field((key==='before'?'Baseline':'Later')+' subject JSON pointer',h('input',{value:proofs[key]?.pointer||'',disabled:busy,placeholder:'/id',onChange:e=>{setProofs({...proofs,[key]:{...proofs[key],pointer:e.target.value}});invalidate();}}))))),
          ui.actions(ui.button('Compare evidence',()=>act('compare_evidence',inputs(),value=>{setComparison(value);setOutcome(value.allowed_outcomes[0]);setVerified(false);}),busy||!before||!after,{tone:'primary'})),
          comparison&&ui.surface('Review comparison','Choose an outcome supported by the captured evidence.',ui.status(comparison.comparable?(comparison.changed?'Response fingerprint changed. Review the relevant conditions.':'Response fingerprint unchanged. A fix is not established.'):comparison.reasons.join(' ')),
            ui.field('Reviewed outcome',h('select',{value:outcome,onChange:e=>setOutcome(e.target.value)},...comparison.allowed_outcomes.map(value=>h('option',{key:value,value},value.replaceAll('_',' '))))),
            ui.field('Review note',h('textarea',{value:note,maxLength:2000,placeholder:'Describe the conditions and evidence supporting this outcome.',onChange:e=>setNote(e.target.value)})),
            ui.field('I verified the relevant conditions for this outcome.',h('input',{type:'checkbox',checked:verified,onChange:e=>setVerified(e.target.checked)})),
            ui.button('Save reviewed outcome',()=>act('review_evidence',{before:comparison.before,after:comparison.after,mode:comparison.mode,outcome,note,verified},()=>{setNotice('Reviewed outcome saved.');setPreview(null);}),busy||!note.trim()||(['fixed','still_reproducible'].includes(outcome)&&!verified),{tone:'primary'}),ui.details('Comparison details',comparison))),
        h('h3',null,'Reviewed comparisons'),...data.reviews.map(row=>ui.row(row.outcome.replaceAll('_',' '),h('small',null,ui.short(row.id)+' · '+(row.current?'Current context':'Snapshot changed · review again')),
          ui.field('Include review '+ui.short(row.id),h('input',{type:'checkbox',disabled:!row.current&&!selected.some(r=>r.id===row.id),checked:selected.some(r=>r.id===row.id),onChange:e=>{setSelected(e.target.checked?[...selected,{target:row.target,id:row.id,revision:row.revision}]:selected.filter(r=>r.id!==row.id));setPreview(null);setReviewed(false);}})),row.id)),
        !data.reviews.length?ui.empty('No reviewed comparisons yet.'):ui.surface('Evidence bundle','Select current reviews, inspect redactions and download the reviewed document.',
          ui.field('Additional redaction terms · one per line',h('textarea',{value:redactions,maxLength:6400,onChange:e=>{setRedactions(e.target.value);setPreview(null);setReviewed(false);}})),
          ui.actions(ui.button('Prepare redacted bundle',()=>act('prepare_report',{selections:selected,redactions:redactions.split('\n').map(s=>s.trim()).filter(Boolean)},value=>{setPreview(value);setReviewed(false);}),busy||!selected.length,{tone:'primary'}),ui.button('Clear selection',()=>{setSelected([]);setPreview(null);setReviewed(false);},busy||!selected.length)),
          preview&&h('div',null,ui.details('Review redacted document',preview.document),h('p',{className:'db-muted'},'Exports contain metadata, hashes and scrubbed review notes. Inspect the complete document for sensitive text before downloading.'),
            ui.field('I reviewed this redacted document for sharing.',h('input',{type:'checkbox',checked:reviewed,onChange:e=>setReviewed(e.target.checked)})),
            ui.button('Download reviewed bundle',()=>act('export_report',{preview_id:preview.preview_id,sha256:preview.sha256,reviewed},download),busy||!reviewed,{tone:'primary'}))),
        h('p',{className:'db-hint'},'Latest 100 observations and 50 reviews. Snapshot changes require a new review. Comparisons send no target requests.')));
  }};
}
