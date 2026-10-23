// Ordinary public DOM inspection. Scroll the native virtual list so unmounted
// rows are inspected too; no website state objects or private endpoints are read.
async ([assistant]) => {
  const users = '[data-message-author-role="user"], [data-role="user"], .ds-user-message, .ds-message';
  const clean = el => {
    const copy = el.cloneNode(true);
    copy.querySelectorAll('button,[role="button"],svg,.ds-tooltip,[role="tooltip"],textarea,' +
      '[data-role="reasoning"],[data-message-part="reasoning"],.ds-think-content')
      .forEach(node => node.remove());
    return copy.textContent;
  };
  const mounted = () => {
    const answers = [...document.querySelectorAll(assistant)]
      .filter(el => !el.parentElement?.closest(assistant));
    const candidates = [...document.querySelectorAll(users)].filter(el =>
      !el.matches(assistant) && !el.closest(assistant) && !el.querySelector(assistant) &&
      !el.matches('[data-role="reasoning"], .ds-think-content') &&
      !el.closest('[data-role="reasoning"], .ds-think-content'));
    const top = candidates.filter(el => !candidates.some(p => p !== el && p.contains(el)));
    return [...top.map(el => ({el,role:'user'})), ...answers.map(el => ({el,role:'assistant'}))]
      .sort((a,b) => a.el.compareDocumentPosition(b.el) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1);
  };
  const host = [...document.querySelectorAll('.ds-virtual-list-visible-items')]
    .find(el => el.querySelector(users + ',' + assistant));
  let scroll = null;
  if (host) {
    for (let p=host.parentElement; p; p=p.parentElement) {
      if (/auto|scroll/.test(getComputedStyle(p).overflowY) && p.scrollHeight > p.clientHeight + 4) {
        scroll=p; break;
      }
    }
  }
  let rows, steps=0;
  if (scroll) {
    const saved=scroll.scrollTop, collected=[], started=performance.now();
    const wait=() => new Promise(resolve => setTimeout(resolve,60));
    window.__gatewayTranscriptAbort=false;
    try {
      scroll.scrollTop=0;
      await wait();
      for (; steps<120; steps++) {
        if (window.__gatewayTranscriptAbort || performance.now()-started > 7000) {
          window.__gatewayTranscriptScan={virtual:true,steps,messages:collected.length,
            valid:false,reason:'scan_budget'};
          return null;
        }
        const batch=[];
        let lastBottom=scroll.scrollTop;
        for (const row of mounted()) {
          let slot=row.el;
          while (slot.parentElement && slot.parentElement !== host) slot=slot.parentElement;
          if (slot.parentElement !== host) return null;
          batch.push({role:row.role,text:clean(row.el)});
          lastBottom=Math.max(lastBottom, slot.getBoundingClientRect().bottom +
            scroll.scrollTop - scroll.getBoundingClientRect().top);
        }
        // Native virtualization remeasures old rows as the viewport moves.
        // Layout coordinates therefore cannot identify messages. Stitch exact
        // ordered overlaps instead. Ambiguous repeated windows fail closed.
        const equal=(a,b) => a.role===b.role && a.text===b.text;
        if (!batch.length) return null;
        if (!collected.length) collected.push(...batch);
        else {
          let overlap=Math.min(collected.length,batch.length);
          for (; overlap>0; overlap--) {
            if (batch.slice(0,overlap).every((row,i) =>
              equal(row,collected[collected.length-overlap+i]))) break;
          }
          let matches=0;
          if (overlap) for (let i=0;i<=collected.length-overlap;i++) {
            if (batch.slice(0,overlap).every((row,j) => equal(row,collected[i+j]))) matches++;
          }
          if (!overlap || matches!==1) {
            window.__gatewayTranscriptScan={virtual:true,steps,messages:collected.length,
              valid:false,reason:overlap?'ambiguous_overlap':'missing_overlap'};
            return null;
          }
          collected.push(...batch.slice(overlap));
        }
        const end=Math.max(0,scroll.scrollHeight-scroll.clientHeight);
        if (scroll.scrollTop >= end-2) break;
        const before=scroll.scrollTop;
        // Entire mounted message bodies have already been inspected. Jump
        // across a tall prompt/thinking row while retaining its last overlap,
        // rather than spending hundreds of viewport steps on the same row.
        scroll.scrollTop=Math.min(end,Math.max(before+Math.max(1,scroll.clientHeight*0.5),
          lastBottom-scroll.clientHeight*0.25));
        await wait();
        if (scroll.scrollTop <= before && scroll.scrollTop < end-2) return null;
      }
      if (steps>=120) return null;
      rows=collected;
    } finally {
      scroll.scrollTop=saved;
      await wait();
    }
  } else {
    rows=mounted().map(({el,role}) => ({role,text:clean(el)}));
  }
  const valid=rows.length > 0 && rows.length%2===0 &&
    rows.every((row,i) => row.role===(i%2?'assistant':'user') && row.text.trim());
  window.__gatewayTranscriptScan={virtual:!!scroll,steps,messages:rows.length,valid};
  return valid ? {text:rows} : null;
}
