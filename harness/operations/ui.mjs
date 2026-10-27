// Shared controls inside the native Settings shell; theme colors follow Harness.
export function createSettingsUI(React, Native = {}, stylesheet = '') {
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
${stylesheet}
`;document.head.appendChild(style);
  }
  const paths={shield:'M12 3 4 6v6c0 5 8 9 8 9s8-4 8-9V6l-8-3Zm-4 9 3 3 5-6',
    info:'M12 8h.01M12 11v5M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z',
    alert:'M12 8v5m0 3h.01M10 4 2 18h20L14 4a2 2 0 0 0-4 0Z'};
  const icon=name=>h('svg',{className:'db-icon',viewBox:'0 0 24 24',fill:'none',stroke:'currentColor',strokeWidth:1.6,strokeLinecap:'round',strokeLinejoin:'round','aria-hidden':true},h('path',{d:paths[name]||paths.info}));
  return {h,icon,
    section:(title,description,...children)=>h('section',{className:'db-settings','aria-label':title},h('header',{className:'db-heading'},h('h2',null,title),description&&h('p',{className:'db-muted'},description)),...children),
    button:(label,onClick,disabled=false,extra={})=>{
      const {tone='secondary',className='',...props}=extra;
      return h('button',{type:'button',className:'db-button '+className,'data-tone':tone,onClick,disabled,...props},label);
    },
    actions:(...children)=>h('div',{className:'db-actions'},...children),
    row:(title,body,action,key=title)=>h('div',{className:'db-row',key,role:'group','aria-label':title},h('div',{className:'db-row-body'},h('strong',null,title),body&&h('div',null,body)),action),
    status:(text,error=false)=>text&&h('div',{className:'db-status',role:error?'alert':'status'},icon(error?'alert':'info'),h('span',null,text)),
    empty:text=>h('p',{className:'db-empty'},text),
    details:(label,value)=>h('details',null,h('summary',null,label),h('pre',null,typeof value==='string'?value:JSON.stringify(value,null,2))),
    badge:text=>h('span',{className:'db-badge'},text),
    metric:(label,value)=>h('div',{className:'db-metric',key:label},h('strong',null,value??'—'),h('small',null,label)),
    field:(label,control)=>control.props?.type==='checkbox'?
      h('label',{className:'db-field db-check',key:label},React.cloneElement(control,{'aria-label':label}),h('span',null,label)):
      h('label',{className:'db-field',key:label},h('span',null,label),React.cloneElement(control,{'aria-label':label})),
    surface:(title,description,...children)=>h('section',{className:'db-surface'},h('h3',null,title),description&&h('p',null,description),...children),
    footer:(summary,...buttons)=>h('div',{className:'db-footer'},summary&&h('div',{className:'db-footer-summary'},summary),h('div',{className:'db-actions'},...buttons)),
    protected:text=>h('div',{className:'db-protected'},icon('shield'),h('span',null,text)),
    path:value=>String(value||'').replaceAll('\\','/').split('/').filter(Boolean).slice(-2).join(' / '),
    short:value=>value?String(value).slice(0,12):'Unavailable',
  };
}
