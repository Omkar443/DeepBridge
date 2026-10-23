// Authorization comes from durable HUMAN messages, never tool/page/model arguments.
export function humanMessages(agent) {
  const session = agent?.session;
  if (!session) return [];
  const messages = [];
  for (let seq = 0; seq < session.seq; seq++) {
    const event = session.eventAt(seq);
    const message = event?.data?.message ?? event?.data;
    if (event?.type !== 'user/message' || message?.role !== 'user' || message?.source?.kind !== 'user') continue;
    const text = (message.content || []).filter(b => b.type === 'text').map(b => b.text).join('\n');
    // Quoted documents/code do not constitute a target declaration.
    messages.push(text.replace(/```[\s\S]*?```/g, '').split('\n').filter(line => !/^\s*>/.test(line)).join('\n'));
  }
  return messages;
}

export function canonicalTarget(value) {
  if (typeof value !== 'string' || !value || /[\\\x00-\x20]/.test(value))
    throw new Error('An explicit HTTPS target is required');
  const url = new URL(/^[a-z]+:\/\//i.test(value) ? value : 'https://' + value);
  if ((url.protocol !== 'https:' && !(url.protocol === 'http:' && ['localhost','127.0.0.1'].includes(url.hostname))) ||
      url.username || url.password || url.hash) throw new Error('An explicit HTTPS target is required');
  return url;
}

function startsWithTargetDirective(text) {
  const first=text.split('\n').find(line=>line.trim())?.trim() || '';
  const prefix=/^(?:(?:please|now|can you|could you)\s+)*(?:test|audit|scan|investigate|check|hunt|target)\b\s*:?(?:\s+(?:the\s+)?(?:target|site|host))?\s+/i;
  const validToken=value=>{
    try {
      const token=value.replace(/[),.;!?]+$/, ''), urls=declaredUrls(token);
      return urls.length === 1 && canonicalTarget(token).origin === urls[0].origin;
    } catch {return false;}
  };
  const match=prefix.exec(first);
  if (match) return validToken(first.slice(match[0].length).split(/\s+/)[0]);
  const words=first.split(/\s+/);
  if (!validToken(words[0])) return false;
  return /^(?:please\s+)?(?:test|audit|scan|check|hunt)\b/i.test(words.slice(1).join(' '));
}

function declaredUrls(text) {
  const matches = text.match(/(?<![\w/@.-])(?:https?:\/\/[^\s<>"'`]+|\b(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}(?::\d+)?(?:\/[^\s<>"'`]*)?)/gi) || [];
  return matches.map(value => value.replace(/[),.;!?]+$/, '')).flatMap(value => {
    try { return [canonicalTarget(value)]; } catch { return []; }
  });
}

export function authorizedTarget(agent, requested) {
  const target = canonicalTarget(requested);
  for (const text of humanMessages(agent).reverse()) {
    const urls = declaredUrls(text);
    if (!urls.length) continue;
    // A document containing the word "test" and a URL is not a human target
    // grant. Require a direct opening declaration at the start of the message.
    const denied=/\b(?:do\s+not|don't|never|exclude|out.of.scope)\b[^.!?\n]{0,100}(?:https?:\/\/|[a-z0-9-]+\.[a-z]{2,})/i.test(text);
    if (denied && urls.some(url=>url.origin === target.origin)) throw new Error('This human message does not authorize opening that target.');
    if (!startsWithTargetDirective(text)) continue;
    const origins = new Set(urls.map(url => url.origin));
    if (origins.size !== 1 || !origins.has(target.origin) ||
        !/\b(?:test|testing|audit|hunt|hunting|target|scan|investigate|check)\b/i.test(text) ||
        denied)
      throw new Error('Declare one exact target in your own message, for example: Test https://example.com authenticated and anonymous. Use the CLI for custom write scope.');
    return target;
  }
  throw new Error('Opening a target requires an explicit target declaration in a human chat message.');
}

export function humanConfirmedLogin(agent, origin) {
  const latest = humanMessages(agent).at(-1) || '';
  const urls = declaredUrls(latest);
  return /\b(?:(?:login|log in|sign in|verification)\s+(?:is\s+)?(?:complete|completed|done|ready)|logged in|signed in|resume(?: testing)?)\b/i.test(latest) &&
    (!urls.length || urls.every(url => url.origin === origin)) &&
    !/\b(?:not|haven't|didn't|don't|unable|failed)\b/i.test(latest);
}

export function latestHumanTurn(agent) {
  const session=agent?.session;
  for (let seq=(session?.seq || 0)-1;seq>=0;seq--) {
    const event=session.eventAt(seq), message=event?.data?.message ?? event?.data;
    if (event?.type === 'user/message' && message?.source?.kind === 'user') return seq;
  }
  return -1;
}

export function recovery(code, status, operation, actionId) {
  if (operation === 'login') return {state:'awaiting_login',next_operation:'status',
    message:'Keep the manual browser open. The human can finish login and say "Login complete"; use resume then. Do not poll with model requests.'};
  if (code === 'login_required') return {state: 'awaiting_login', next_operation: 'login',
    message: 'Open manual login and wait for the human Resume control; anonymous GETs can continue.'};
  if (['authentication_required','invalid_api_key'].includes(code)) return {state:'blocked',
    message:'Local gateway authentication needs normal repair. Do not repeat requests or expose credentials.'};
  if ([400,403,409,422].includes(status) && ['invalid_request_error','validation_error'].includes(code))
    return {state:'blocked',automatic_replay:false,
      message:'Use the public validation reason to correct arguments or obtain the required scope/action approval. Do not repeat unchanged calls or broaden scope automatically.'};
  if (actionId) return {state:'blocked', next_operation:'result', action_id:actionId,
    message:'Inspect this durable action receipt and already captured evidence. Never replay an uncertain request.'};
  return {state:'blocked', retryable: ['list','status','evidence','search_evidence','result'].includes(operation) && status >= 500,
    message:'Preserve progress and report the specific blocker. Continue independent checks; do not loop unchanged calls.'};
}
