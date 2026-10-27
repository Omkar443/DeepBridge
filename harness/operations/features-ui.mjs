export function createFeatureSections(React,ui){
  const h=React.createElement;
  function skills(request){return function Skills(){
    const [data,setData]=React.useState(null),[error,setError]=React.useState(''),[notice,setNotice]=React.useState('');
    const [session,setSession]=React.useState(''),[query,setQuery]=React.useState(''),[source,setSource]=React.useState('all'),[page,setPage]=React.useState(0),[busy,setBusy]=React.useState(false);
    React.useEffect(()=>{let alive=true,timer;async function poll(){try{const value=await request({op:'skills',session_id:session||undefined});if(alive){setData(value);setError('');}}
      catch(e){if(alive)setError(e.message);}finally{if(alive)timer=setTimeout(poll,3000);}}poll();return()=>{alive=false;clearTimeout(timer);};},[session]);
    async function act(op,item){setBusy(true);setError('');try{const value=await request({op,name:item.name,version:item.version});setNotice(value.state.replaceAll('_',' '));setData(await request({op:'skills',session_id:session||undefined}));}
      catch(e){setError(e.message);}finally{setBusy(false);}}
    const rows=data?[...data.items,...data.native.personal].filter(item=>(source==='all'||item.source===source)&&item.name.includes(query.toLowerCase())).sort((a,b)=>Number(b.lab_registered)-Number(a.lab_registered)||a.name.localeCompare(b.name)):[];
    const shown=rows.slice(page*20,(page+1)*20);
    return ui.section('Skills & labs','Find your skills, check session availability and validate versions before promotion.',
      ui.status(error,true),ui.status(notice),!data?ui.empty('Loading skill readiness…'):h(React.Fragment,null,
        ui.status(data.receipt_warning,true),
        data.promotion_recovery?.blocked.length>0&&ui.status('A retained skill promotion needs inspection. Previous files are preserved.',true),
        ui.field('Availability scope',h('select',{value:session,onChange:e=>setSession(e.target.value)},h('option',{value:''},'Workspace discovery'),...data.native.sessions.map(s=>h('option',{key:s.id,value:s.id},'Session '+ui.short(s.id))))),
        !data.native.discovery_complete&&ui.status('Skill discovery is incomplete. Availability is not confirmed.',true),
        h('div',{className:'db-grid'},ui.field('Find a skill',h('input',{type:'search',value:query,placeholder:'Skill name',onChange:e=>{setQuery(e.target.value);setPage(0);}})),
          ui.field('Source',h('select',{value:source,onChange:e=>{setSource(e.target.value);setPage(0);}},h('option',{value:'all'},'All sources'),h('option',{value:'bundled'},'Bundled with DeepBridge'),h('option',{value:'personal_windows'},'Personal · Windows'),h('option',{value:'personal_wsl'},'Personal · WSL'),h('option',{value:'project'},'Project')))),
        h('div',{className:'db-list-heading'},h('span',null,rows.length+' installed entries'),h('span',null,data.native.available.length+' available in this scope')),
        ...shown.map(item=>{
          const available=data.native.available.find(s=>s.name===item.name),matching=available?.version===item.version;
          const ready=item.integrity==='valid'&&item.dependencies.every(dep=>dep.available),passed=item.evaluation?.state==='passed';
          return ui.row(item.name,h('div',null,h('small',null,({bundled:'Bundled with DeepBridge',personal_windows:'Personal · Windows',personal_wsl:'Personal · WSL',project:'Project'})[item.source]||item.source.replaceAll('_',' ')),
            h('p',null,!data.native.discovery_complete?'Availability unverified':available?(matching?'Available · version matches':'Available · another version wins'):'Not available in this scope'),
            item.lab_registered?h('p',null,'Evaluation: '+(item.evaluation?.state||'not_evaluated').replaceAll('_',' ')):h('small',null,'No registered lab'),
            item.dependencies.length>0&&h('p',null,item.dependencies.map(dep=>dep.name+': '+(dep.available?'ready':'missing')).join(' · ')),
            ui.details('Readiness details',{version:item.version,evaluation:item.evaluation,available,integrity:item.integrity})),
            item.lab_registered&&ui.actions(ui.button('Evaluate',()=>act('evaluate_skill',item),busy||data.running||!ready),
              ui.button(matching?'Available':'Promote',()=>act('promote_skill',item),busy||!passed||!ready||matching,{tone:matching?'secondary':'primary'})),item.id);
        }),!shown.length&&ui.empty('No skills match this selection.'),
        ui.actions(ui.button('Previous',()=>setPage(page-1),page===0),h('small',null,'Page '+(page+1)),ui.button('Next',()=>setPage(page+1),(page+1)*20>=rows.length)),
        h('details',null,h('summary',null,'About skill versions and evaluations'),h('p',null,'Evaluated versions cover every bundle resource; other versions identify the skill definition. Labs check local controls, not a remote target or model behavior.'))));
  };}
  function budgets(request){return function Budgets(){
    const [data,setData]=React.useState(null),[target,setTarget]=React.useState(null),[draft,setDraft]=React.useState(null);
    const [revision,setRevision]=React.useState(null);
    const [error,setError]=React.useState(''),[notice,setNotice]=React.useState(''),[busy,setBusy]=React.useState(false);
    React.useEffect(()=>{let alive=true,timer;async function poll(){try{const value=await request({op:'budgets'});if(alive){setData(value);setError('');}}
      catch(e){if(alive)setError(e.message);}finally{if(alive)timer=setTimeout(poll,3000);}}poll();return()=>{alive=false;clearTimeout(timer);};},[]);
    const item=target===null?data?.targets[0]:data?.targets.find(row=>row.target===target);
    React.useEffect(()=>{setDraft(item?{...item.budget.policy}:null);setRevision(item?item.budget.revision:null);},[item?.target]);
    async function save(){if(!item||!draft)return;setBusy(true);setError('');try{
      const value=await request({op:'save_budget',change:{target:item.target,revision,policy:draft}});
      setNotice('Shared limits saved. Existing usage is retained.');setDraft({...value.budget.policy});setRevision(value.budget.revision);setData(await request({op:'budgets'}));
    }catch(e){setError(e.message);}finally{setBusy(false);}}
    const numeric=(label,key,divisor=1,step=1)=>ui.field(label,h('input',{type:'number',min:0,step,value:((draft?.[key]??0)/divisor),
      onChange:e=>setDraft({...draft,[key]:Math.round(Number(e.target.value)*divisor)})}));
    return ui.section('Target budgets','Shared across accounts, agents and background jobs for each declared target.',
      ui.status(error,true),ui.status(notice),!data?ui.empty('Loading target allowances…'):!data.targets.length?ui.empty('Declare a target through Harness to configure its shared limits.'):
      h(React.Fragment,null,ui.field('Target',h('select',{value:item?.target||'',onChange:e=>{setTarget(e.target.value);setDraft(null);setRevision(null);setNotice('');}},h('option',{value:''},'Choose a declared target'),
        ...data.targets.map(row=>h('option',{key:row.target,value:row.target},row.origin+' · '+row.accounts+' account(s)')))),
        !item?ui.empty(target?'This target closed. Choose a current target.':'Choose a declared target to inspect its shared limits.'):h(React.Fragment,null,
          ui.status(item.budget.policy.enabled?'Shared limits enforced':'Shared limits are not enabled'),
          h('div',{className:'db-metrics'},ui.metric('Requests remaining',item.budget.policy.enabled?item.budget.remaining.requests:'Unlimited'),
            ui.metric('Active transfers',item.budget.active),ui.metric('Body budget remaining',item.budget.policy.enabled?(item.budget.remaining.download_bytes/1024**2).toFixed(2)+' MiB':'Unlimited'),
            ui.metric('Estimated spend remaining',item.budget.policy.estimated_request_microusd>0?'$'+(item.budget.remaining.spend_microusd/1e6).toFixed(4):'No estimate set')),
          item.budget.uncertain_requests>0&&ui.status(item.budget.uncertain_requests+' uncertain transfer(s) charged conservatively.'),
          item.budget.overrun_bytes>0&&ui.status('In-flight transfers exceeded their reservations. Further dispatch uses the charged total.',true),
          revision!==null&&revision!==item.budget.revision&&ui.status('Policy changed elsewhere. Refresh it before saving.',true),
          draft&&ui.surface('Shared limit policy','These allowances apply across managed activity for this target.',ui.field('Enforce shared limits',h('input',{type:'checkbox',checked:draft.enabled,onChange:e=>setDraft({...draft,enabled:e.target.checked})})),
            h('div',{className:'db-grid'},numeric('Requests per window','requests'),numeric('Window · seconds','window_seconds'),
              numeric('Concurrent requests','concurrency'),numeric('Requests per second','requests_per_second'),
              numeric('Download allowance · MiB','download_bytes',1024**2,.0625),numeric('Response capture ceiling · MiB','response_reservation_bytes',1024**2,.0625),
              numeric('Estimated spending limit · USD','spend_limit_microusd',1e6,.001),numeric('Estimated cost per request · USD','estimated_request_microusd',1e6,.000001)),
            ui.actions(ui.button('Save shared limits',save,busy||item.budget.active>0||revision!==item.budget.revision,{tone:'primary'}),
              ui.button('Refresh policy',()=>{setDraft({...item.budget.policy});setRevision(item.budget.revision);setNotice('');},busy))),
          h('details',null,h('summary',null,'How shared limits are measured'),h('p',null,'Reservations are checked before automated dispatch. Browser transfers already in flight may overrun a reservation; measured overruns remain charged. Manual login browsing is separate. Spending uses your configured estimate, not a provider invoice.')),
          ui.details('Shared ledger details',item.budget))));
  };}
  return [{id:'deepbridge-skills',label:'Skills & labs',order:50,create:skills},
    {id:'deepbridge-budgets',label:'Target budgets',order:60,create:budgets}];
}
