export function installBranding(ctx,React,identity,stylesheet) {
  const h=React.createElement;
  function Mark({size=32,className=''}) {
    const width=size===24?36:size;
    return h('svg',{className:'db-bridge-mark '+className,viewBox:'0 0 100 84',width,height:width*.84,fill:'none',stroke:'currentColor',strokeWidth:2.4,strokeLinecap:'round',strokeLinejoin:'round','aria-hidden':true},h('path',{d:identity.path}));
  }
  function Name(){return h('span',{className:'db-product-name'},identity.name);}
  function Hero(){return h('span',{className:'db-hero-brand'},h(Mark,{size:96}),
    h('span',{className:'db-hero-title',role:'heading','aria-level':1},identity.name),
    h('span',{className:'db-hero-tagline'},identity.tagline));}
  function Credit({wide}) {return wide?h('small',{className:'db-brand-credit'},'Built with open-source Harness'):null;}
  for(const [slot,component] of [['sidebar.brand.mark',Mark],['sidebar.brand.name',Name],['conversation.hero.brand.mark',Hero],['sidebar.footer.action',Credit]])
    ctx.slots.inject(slot,()=>ctx.slots.register({name:slot,id:'deepbridge-branding',order:1000},component));
  ctx.effect(()=>{
    const style=document.createElement('style');style.dataset.deepbridgeBranding='';style.textContent=stylesheet;document.head.appendChild(style);
    const brandTitle=()=>{const next=identity.title(document.title);if(document.title!==next)document.title=next;};
    brandTitle();
    // Observe only the document head; chat text, logs and provider content are never rewritten.
    const observer=new MutationObserver(brandTitle);observer.observe(document.head,{subtree:true,childList:true,characterData:true});
    const previousIcons=[...document.head.querySelectorAll('link[rel~="icon"]')].map(link=>({link,href:link.getAttribute('href')}));
    for(const {link} of previousIcons)link.remove();
    const favicon=document.createElement('link');favicon.rel='icon';favicon.type='image/svg+xml';favicon.href='data:image/svg+xml,'+encodeURIComponent(identity.favicon);document.head.appendChild(favicon);
    return ()=>{observer.disconnect();style.remove();favicon.remove();for(const {link,href} of previousIcons){if(href!==null)link.setAttribute('href',href);document.head.appendChild(link);}};
  },'deepbridge.branding');
}
