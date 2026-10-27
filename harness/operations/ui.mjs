// Shared controls inside the native Settings shell; theme colors follow Harness.
export function createSettingsUI(React, Native = {}) {
  const h=React.createElement;
  if(typeof document!=='undefined'&&!document.querySelector('style[data-deepbridge-settings]')){
    const style=document.createElement('style');style.dataset.deepbridgeSettings='1';
    style.textContent=`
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
