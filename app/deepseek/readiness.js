// Notify Python when an existing page becomes usable; never navigate or submit.
config => {
  if (window !== window.top || location.origin !== 'https://chat.deepseek.com') return;
  const visible = el => {
    if (!el || getComputedStyle(el).visibility === 'hidden') return false;
    const box=el.getBoundingClientRect(); return box.width > 0 && box.height > 0;
  };
  let previous=false;
  const scan=() => {
    const input=[...document.querySelectorAll(config.input)].some(el => visible(el) &&
      !el.disabled && !el.readOnly && el.getAttribute('aria-disabled') !== 'true');
    const blocked=[...document.querySelectorAll(config.auth + ', ' + config.challenge)].some(visible) ||
      [...document.querySelectorAll(config.alerts)].some(el => visible(el) &&
        Object.values(config.patterns).some(pattern => new RegExp(pattern,'i').test(el.innerText)));
    const ready=input && !blocked;
    if (ready && !previous) void window.gatewayPageReady({ready:true}).catch(() => {});
    previous=ready;
  };
  const install=() => {
    const observer=new MutationObserver(scan);
    observer.observe(document.documentElement,{childList:true,subtree:true,attributes:true,
      attributeFilter:['class','style','disabled','readonly','aria-disabled']});
    scan();
  };
  if (document.documentElement) install();
  else addEventListener('DOMContentLoaded',install,{once:true});
}
