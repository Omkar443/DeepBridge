// Shared controls inside the native Settings shell; theme colors follow Harness.
export function createSettingsUI(React, Native = {}) {
  const h=React.createElement;
  if(typeof document!=='undefined'&&!document.querySelector('style[data-deepbridge-settings]')){
    const style=document.createElement('style');style.dataset.deepbridgeSettings='1';
    // The pinned shell has no icon slot and uses a gear for every custom row.
    // Tag only our labelled nav buttons; a CSS mask preserves native React DOM,
    // sizing, currentColor and accessible names without patching SDK sources.
    const navIcons={
      'DeepBridge':['connection','M4 7v10m16-10v10M4 12h16M8 8l4 4-4 4m8-8-4 4 4 4'],
      'Skills & labs':['book','M12 6c-3-2-6-2-9-1v14c3-1 6-1 9 1 3-2 6-2 9-1V5c-3-1-6-1-9 1Zm0 0v14'],
      'Target budgets':['wallet','M20 8V5H6a3 3 0 0 0 0 6h15v9H6a3 3 0 0 1-3-3V8m18 4h-6v5h6m-4-2.5h.01'],
      'Retest & reports':['report-check','M8 3H5v18h14V3h-3M8 2h8v4H8V2Zm0 11 3 3 5-5'],
      'Offline rehearsal':['playback','M4 8a9 9 0 1 1-1 7M4 3v5h5m1 0 6 4-6 4V8Z'],
      'Chat cleanup':['trash','M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7'],
    };
    const navRules=Object.values(navIcons).map(([name,path])=>{
      const svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="'+path+'"/></svg>';
      const url='url("data:image/svg+xml,'+encodeURIComponent(svg)+'")';
      return '[role="dialog"] nav button[data-deepbridge-nav-icon="'+name+'"]::before{-webkit-mask-image:'+url+';mask-image:'+url+'}';
    }).join('\n');
    const tagIcons=()=>{
      for(const button of document.querySelectorAll('[role="dialog"] nav button')){
        const entry=navIcons[button.querySelector(':scope > span')?.textContent?.trim()];
        if(entry)button.setAttribute('data-deepbridge-nav-icon',entry[0]);
        else button.removeAttribute('data-deepbridge-nav-icon');
      }
    };
    const navObserver=new MutationObserver(tagIcons);
    navObserver.observe(document.body||document.documentElement,{childList:true,subtree:true});
    tagIcons();
    style.textContent=`
[role="dialog"] nav button[data-deepbridge-nav-icon]>svg{display:none}
[role="dialog"] nav button[data-deepbridge-nav-icon]::before{content:"";display:block;width:16px;height:16px;flex:none;background:currentColor;-webkit-mask-repeat:no-repeat;mask-repeat:no-repeat;-webkit-mask-position:center;mask-position:center;-webkit-mask-size:contain;mask-size:contain}
${navRules}
.db-settings{font:inherit;color:var(--dsw-alias-label-primary);min-width:0;padding:4px 0 12px}
.db-settings h2{font-size:18px;line-height:26px;font-weight:500;margin:0 0 6px}.db-settings h3{font-size:14px;font-weight:500;margin:20px 0 10px}
.db-settings p{margin:6px 0 12px;line-height:1.5}.db-settings small,.db-muted{color:var(--dsw-alias-label-secondary);font-size:12px}
.db-settings .db-actions,.db-settings .db-tabs{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:12px 0}
.db-settings .db-row{display:flex;gap:12px;align-items:flex-start;justify-content:space-between;padding:12px 0;border-bottom:1px solid color-mix(in srgb,currentColor 10%,transparent)}
.db-settings .db-row>div{min-width:0}.db-settings .db-row strong{font-weight:500}.db-settings .db-row p{margin:4px 0}
.db-settings .db-metrics{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:16px 0}
.db-settings .db-metric{padding:12px 14px;background:var(--dsw-alias-bg-layer-1);border-radius:12px}.db-settings .db-metric strong{display:block;font-size:20px;font-weight:500}
.db-settings [aria-selected=true]{background:var(--dsw-alias-interactive-bg-hover)}
.db-settings .db-status{padding:10px 12px;border-radius:10px;background:var(--dsw-alias-bg-layer-1);font-size:13px;margin:10px 0}.db-settings [role=alert]{color:var(--dsw-alias-state-error-primary)}
.db-settings details{margin:8px 0;font-size:12px}.db-settings summary{cursor:pointer;color:var(--dsw-alias-label-secondary)}
.db-settings code,.db-settings pre{font-size:11px;overflow-wrap:anywhere;white-space:pre-wrap;max-width:100%}
.db-settings label{display:block;font-size:13px;margin:10px 0}.db-settings label input[type=checkbox]{margin-right:8px;accent-color:var(--dsw-alias-label-primary)}
.db-settings input:not([type=checkbox]),.db-settings select,.db-settings textarea{box-sizing:border-box;font:inherit;color:inherit;background:var(--dsw-alias-bg-layer-1);border:1px solid color-mix(in srgb,currentColor 18%,transparent);border-radius:8px;padding:8px 10px;max-width:100%;width:100%}
.db-settings textarea{min-height:88px;resize:vertical}.db-settings .db-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 12px}
.db-settings .db-empty{color:var(--dsw-alias-label-secondary);padding:18px 0;font-size:13px}.db-settings .db-scroll{max-height:320px;overflow:auto}
.db-settings .db-badge{font-size:11px;border-radius:6px;padding:2px 6px;background:var(--dsw-alias-bg-layer-1);white-space:nowrap}
@media(max-width:600px){.db-settings .db-grid{grid-template-columns:1fr}.db-settings .db-row{flex-wrap:wrap}}
`;document.head.appendChild(style);
  }
  return {h,
    section:(title,description,...children)=>h('section',{className:'db-settings','aria-label':title},h('h2',null,title),description&&h('p',{className:'db-muted'},description),...children),
    button:(label,onClick,disabled=false,extra={})=>h(Native.Button||'button',{type:'button',variant:'outline',size:'sm',onClick,disabled,...extra},label),
    actions:(...children)=>h('div',{className:'db-actions'},...children),
    row:(title,body,action,key=title)=>h('div',{className:'db-row',key,role:'group','aria-label':title},h('div',null,h('strong',null,title),body&&h('div',null,body)),action),
    status:(text,error=false)=>text&&h('div',{className:'db-status',role:error?'alert':'status'},text),
    empty:text=>h('p',{className:'db-empty'},text),
    details:(label,value)=>h('details',null,h('summary',null,label),h('pre',null,typeof value==='string'?value:JSON.stringify(value,null,2))),
    badge:text=>h('span',{className:'db-badge'},text),
    metric:(label,value)=>h('div',{className:'db-metric',key:label},h('strong',null,value??'—'),h('small',null,label)),
    field:(label,control)=>h('label',null,h('span',null,label),React.cloneElement(control,{'aria-label':label})),
    short:value=>value?String(value).slice(0,12):'Unavailable',
  };
}
