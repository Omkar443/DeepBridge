// Capture public DOM structure only. Never inspect browser storage or input passwords.
() => {
  const secret = /(?:password|passwd|authorization|csrf|xsrf|(?:^|[_-])token|secret|api[_-]?key)/i;
  const clone = document.documentElement.cloneNode(true);
  for (const el of clone.querySelectorAll('*')) {
    for (const attr of [...el.attributes]) {
      if (secret.test(attr.name)) el.setAttribute(attr.name,'[REDACTED]');
    }
  }
  for (const el of clone.querySelectorAll('input,textarea')) {
    if (el.type === 'password' || secret.test(el.name || el.id || '')) {
      el.setAttribute('value','[REDACTED]');
      if (el.tagName === 'TEXTAREA') el.textContent='[REDACTED]';
    }
  }
  for (const el of clone.querySelectorAll('meta')) {
    if (secret.test(el.name || el.getAttribute('property') || '')) el.content='[REDACTED]';
  }
  const linkNodes = [...document.querySelectorAll('a[href]')];
  const formNodes = [...document.forms];
  const scriptNodes = [...document.scripts];
  const links = linkNodes.slice(0,500).map(el => ({
    href: el.href, text: el.innerText, rel: el.rel,
  }));
  const forms = formNodes.slice(0,100).map(form => ({
    action: form.action, method: form.method,
    fields_truncated: form.elements.length>200,
    fields: [...form.elements].slice(0,200).map(el => ({
      name: el.name, type: el.type, required: !!el.required, disabled: !!el.disabled,
      value: el.type === 'password' || el.type === 'file' || secret.test(el.name || el.id || '')
        ? '[REDACTED]' : el.value, checked: el.checked,
    })),
  }));
  return {
    title: document.title, visible_text: document.body?.innerText || '', html: clone.outerHTML,
    structure_limits: {links_total:linkNodes.length,forms_total:formNodes.length,
      scripts_total:scriptNodes.length,links_truncated:linkNodes.length>500,
      forms_truncated:formNodes.length>100,scripts_truncated:scriptNodes.length>500},
    links, forms, scripts: scriptNodes.slice(0,500).map(el => ({
      src: el.src || null, type: el.type || 'text/javascript', inline: !el.src,
    })),
  };
}
