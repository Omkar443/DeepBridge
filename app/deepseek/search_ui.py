"""Public control/selector metadata, never response text or source destinations."""

SCRIPT = r"""assistant => {
  const all = [...document.querySelectorAll('button, [role="button"], [aria-pressed]')];
  const names = all.map(el => ({name: el.getAttribute('aria-label') || el.innerText || '',
    class: el.className, pressed: el.getAttribute('aria-pressed')}))
    .filter(el => /^(Search|Search the web|联网搜索|搜索|DeepThink|深度思考)$/
      .test(el.name.trim()));
  const target = [...document.querySelectorAll(assistant)].at(-1);
  const scope = target?.closest('[data-role="assistant"], .ds-message') || target;
  return {toggles: names, controls: scope ? [...scope.querySelectorAll('button, [role="button"]')]
    .map(b => ({class: b.className, label: b.getAttribute('aria-label'),
      text: /^\s*\d+\s*$/.test(b.innerText) ? b.innerText.trim() : null})) : [],
    links: scope ? [...scope.querySelectorAll('a')].slice(0,30)
    .map(a => ({class: a.className, role: a.getAttribute('role'),
      dataAttributes: [...a.attributes].map(x => x.name).filter(n => n.startsWith('data-')),
      parent: a.parentElement.className,
      grandparent: a.parentElement.parentElement.className})) : [],
    referenceElements: scope ? [...scope.querySelectorAll(
      '[class*="cite"], [class*="reference"], [class*="search"]')]
      .slice(0,30).map(e => ({tag: e.tagName, class: e.className, role: e.getAttribute('role'),
        attributes: [...e.attributes].map(a => a.name)})) : []};
}"""
