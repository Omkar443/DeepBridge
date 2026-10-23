async ({assistant, override}) => {
  const responses = [...document.querySelectorAll(assistant)];
  const target = responses.at(-1);
  if (!target) return [];
  const visible = el => !!el && el.getBoundingClientRect().width > 0 &&
    el.getBoundingClientRect().height > 0 && getComputedStyle(el).visibility !== 'hidden';
  const selector = override || '[data-role="search-results"] a[href], [data-search-source][href], ' +
    '[data-testid="search-results"] a[href], .ds-search-result a[href], .ds-search-results a[href], ' +
    '.ds-search-source a[href], a[data-citation][href], a[role="doc-biblioref"][href]';
  // Current-response native source controls only, never arbitrary page buttons.
  const scope = target.closest('[data-message-author-role="assistant"], [data-role="assistant"], .ds-message') || target;
  const trigger = [...scope.querySelectorAll('button, [role="button"]')].find(el => visible(el) &&
    /^(?:\d+ (?:sources|results)|Found \d+ (?:sources|results)|View sources|Sources|找到\s*\d+\s*个(?:网页|结果)|参考来源)$/i.test(
      (el.getAttribute('aria-label') || el.innerText || '').trim()));
  if (trigger) {
    trigger.click();
    await new Promise(resolve => {
      let timer;
      const obs = new MutationObserver(() => { obs.disconnect(); clearTimeout(timer); resolve(); });
      obs.observe(document.body, {subtree: true, childList: true});
      timer = setTimeout(() => { obs.disconnect(); resolve(); }, 1000);
    });
  }
  const nodes = [...scope.querySelectorAll(selector)];
  // DeepSeek's numbered citations expose their real destinations in a native
  // hover panel. Only links newly mounted outside the answer by that citation
  // interaction qualify; ordinary Markdown links never do.
  const citationLabels = new Set();
  const nativePopover = '.ds-tooltip, .ds-popover, [role="tooltip"]';
  for (const cite of scope.querySelectorAll('.ds-markdown-cite')) {
    if (!visible(cite)) continue;
    const label = cite.textContent.trim();
    if (/^\d+$/.test(label) && citationLabels.has(label)) continue;
    citationLabels.add(label);
    const before = new Map([...document.querySelectorAll('a[href]')]
      .filter(visible).map(link => [link, link.getAttribute('href')]));
    const freshLinks = () => [...document.querySelectorAll('a[href]')].filter(link =>
      link.closest(nativePopover) && !scope.contains(link) && visible(link) &&
      (!before.has(link) || before.get(link) !== link.getAttribute('href')));
    cite.dispatchEvent(new MouseEvent('mouseover', {bubbles: true}));
    cite.dispatchEvent(new MouseEvent('mouseenter', {bubbles: false}));
    const until = performance.now() + 2000;
    while (!freshLinks().length && performance.now() < until)
      await new Promise(resolve => setTimeout(resolve, 50));
    // Snapshot before hover-out, since React can reuse the same anchor for the
    // next citation. Retaining live nodes would overwrite earlier sources.
    nodes.push(...freshLinks().map(link => link.cloneNode(true)));
    cite.dispatchEvent(new MouseEvent('mouseout', {bubbles: true}));
    cite.dispatchEvent(new MouseEvent('mouseleave', {bubbles: false}));
    await new Promise(resolve => setTimeout(resolve, 200));
  }
  // A portaled native source panel can be outside the assistant container.
  if (trigger) nodes.push(...document.querySelectorAll('[role="dialog"] ' + selector.split(', ').join(', [role="dialog"] ')));
  const seen = new Set(), results = [];
  for (const node of nodes) {
    const href = node.getAttribute('href');
    let url; try { url = new URL(href, location.href); } catch { continue; }
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password ||
        url.hostname === location.hostname || seen.has(url.href)) continue;
    seen.add(url.href);
    results.push({url: url.href, title: node.getAttribute('title') || node.textContent.trim() || url.hostname});
  }
  return results;
}
