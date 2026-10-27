// Session-aware transport for our owned loopback gateway only. No SDK patches,
// global fetch replacement, hidden website API, or implicit model-call retry.
import {createHash} from 'node:crypto';
import {recoveryNotice} from '../recovery-ui/notices.mjs';
import {wireRequest} from './store.mjs';

export function sessionIdentity(project, session) {
  return createHash('sha256').update(JSON.stringify([project, session])).digest('hex');
}

export function failureCode(status, kind) {
  if (kind === 'context_length_exceeded') return 'CONTEXT_WINDOW_EXCEEDED';
  if ([401, 403].includes(status) || kind === 'authentication_required') return 'AUTH';
  if (status === 429 || ['message_frequency_rejected','rate_limited','concurrency_limited'].includes(kind)) return 'RATE_LIMIT';
  if (status === 504 || /timeout/.test(kind || '')) return 'TIMEOUT';
  if (kind === 'browser_context_changed') return 'TRANSPORT';
  return status >= 500 ? 'TRANSPORT' : 'INVALID_REQUEST';
}

export function deadlineOptions(config = {}, budget = {}) {
  const requestTimeoutMs = Math.max(config.requestTimeoutMs ?? 1530000,
    budget.transport_timeout_ms ?? 0);
  // Buffered final output and gateway recovery can consume the whole turn.
  // Keep one absolute upper bound; heartbeat comments do not extend it.
  return {requestTimeoutMs,
    idleTimeoutMs: Math.max(config.idleTimeoutMs ?? requestTimeoutMs, requestTimeoutMs)};
}

export async function* sseData(body) {
  const reader = body.getReader();
  const decoder = new TextDecoder('utf-8', {fatal: true});
  let buffer = '';
  try {
    while (true) {
      const {value, done} = await reader.read();
      buffer += decoder.decode(value, {stream: !done});
      // Bound framing memory; never accept an unbounded unterminated frame.
      if (buffer.length > 4 * 1024 * 1024) throw new Error('Oversized SSE frame');
      let boundary;
      while ((boundary = /\r?\n\r?\n/.exec(buffer))) {
        const frame = buffer.slice(0, boundary.index);
        buffer = buffer.slice(boundary.index + boundary[0].length);
        const data = frame.split(/\r?\n/).filter(line => line.startsWith('data:'))
          .map(line => line.slice(5).replace(/^ /, '')).join('\n');
        if (data) yield data;
      }
      if (done) {
        if (buffer.trim() && !buffer.trim().startsWith(':')) throw new Error('Incomplete SSE frame');
        return;
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

export async function* gatewayStream(options, {gateway, session, epoch,
    requestTimeoutMs = 1530000, idleTimeoutMs = requestTimeoutMs, onRecovery, onProgress, traceId:argumentsTrace}, fetchImpl = fetch) {
  const controller = new AbortController();
  const signal = AbortSignal.any([options.signal ?? new AbortController().signal,
    controller.signal, AbortSignal.timeout(requestTimeoutMs)]);
  const blocks = new Map();
  const toolIndexes = new Map();
  let nextIndex = 0, finished = null, doneSeen = false, idleTimer;
  let idleExpired = false;
  const touch = () => {
    clearTimeout(idleTimer);
    idleTimer = setTimeout(() => {idleExpired = true; controller.abort();}, idleTimeoutMs);
    idleTimer.unref?.();
  };
  const begin = (key, type, fields) => {
    let block = blocks.get(key);
    const events = [];
    if (!block) {
      block = {index: nextIndex++, value: {type, ...fields}};
      blocks.set(key, block);
      events.push({type: 'block-start', index: block.index, blockType: type});
    }
    return {block, events};
  };
  try {
    const response = await fetchImpl(`${gateway}/v1/chat/completions`, {
      method: 'POST', signal,
      headers: {'Content-Type': 'application/json', Authorization: `Bearer ${process.env.SEEKBRIDGE_API_KEY || ''}`,
        'x-deepbridge-session': session, 'x-deepbridge-epoch': String(epoch),
        ...(argumentsTrace ? {'x-deepbridge-trace':argumentsTrace} : {})},
      body: JSON.stringify(wireRequest(options)),
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      const reason = {authentication_required:'waiting_login',service_challenge:'waiting_verification'}[data.error?.code];
      if (reason) {try {onRecovery?.({reason,attempt:1});} catch {}}
      const wait = response.headers.get('Retry-After');
      const cooldown = /^\d+$/.test(wait || '') ? ` Wait at least ${wait} seconds.` : '';
      yield {type: 'finish', reason: {kind: 'error', failure: {
        code: failureCode(response.status, data.error?.code),
        message: (data.error?.message || `DeepBridge request failed (HTTP ${response.status}).`) + cooldown,
      }}};
      return;
    }
    if (!response.body || !response.headers.get('content-type')?.includes('text/event-stream'))
      throw new Error('Expected gateway SSE response');
    touch();
    // Heartbeat comments demonstrate transport liveness but cannot keep a
    // stalled model turn alive forever. Only validated data resets idle time.
    for await (const data of sseData(response.body)) {
      if (data === '[DONE]') { doneSeen = true; break; }
      const packet = JSON.parse(data);
      if (packet.object === 'seekbridge.recovery') {
        const notice=recoveryNotice(packet);
        if (!notice) throw new Error('Invalid recovery notice');
        try {onRecovery?.(notice);} catch {} // UI observers cannot fail a valid stream.
        continue;
      }
      touch();
      if (packet.error) {
        const reason = {authentication_required:'waiting_login',service_challenge:'waiting_verification'}[packet.error.code];
        if (reason) {try {onRecovery?.({reason,attempt:1});} catch {}}
        yield {type: 'finish', reason: {kind: 'error', failure: {
          code: failureCode(502, packet.error.code), message: packet.error.message || 'DeepBridge stream failed.',
        }}};
        return;
      }
      const choice = packet.choices?.[0];
      if (!choice || choice.index !== 0) throw new Error('Invalid gateway choice');
      const delta = choice.delta || {};
      for (const [field, type] of [['reasoning_content', 'reasoning'], ['content', 'text']]) {
        if (delta[field] === undefined || delta[field] === '') continue;
        if (typeof delta[field] !== 'string' || finished) throw new Error('Invalid text delta');
        const {block, events} = begin(type, type, {text: ''});
        yield* events;
        block.value.text += delta[field];
        try{onProgress?.();}catch{} // Metadata observers cannot interrupt delivery.
        yield {type: type === 'text' ? 'text-delta' : 'reasoning-delta', index: block.index, text: delta[field]};
      }
      for (const call of delta.tool_calls || []) {
        if (!Number.isInteger(call.index) || call.index < 0 || call.index >= 16 || finished)
          throw new Error('Invalid tool delta');
        let key = toolIndexes.get(call.index);
        if (!key) {
          if (!call.id || call.type !== 'function' || !call.function?.name)
            throw new Error('Missing tool identity');
          key = `tool:${call.index}`; toolIndexes.set(call.index, key);
        }
        const {block, events} = begin(key, 'tool-call', {
          id: call.id, name: call.function?.name, arguments: '',
        });
        yield* events;
        if ((call.id && call.id !== block.value.id) ||
            (call.function?.name && call.function.name !== block.value.name))
          throw new Error('Tool identity changed');
        const text = call.function?.arguments ?? '';
        if (typeof text !== 'string') throw new Error('Invalid tool arguments');
        block.value.arguments += text;
        try{onProgress?.();}catch{}
        yield {type: 'tool-call-delta', index: block.index, id: block.value.id,
          name: block.value.name, argumentsDelta: text};
      }
      if (choice.finish_reason !== null && choice.finish_reason !== undefined) {
        if (finished) throw new Error('Duplicate terminal choice');
        finished = choice.finish_reason;
      }
    }
    if (!doneSeen || !['stop', 'tool_calls'].includes(finished)) throw new Error('Incomplete gateway stream');
    if (finished === 'tool_calls' && !toolIndexes.size) throw new Error('Missing final tool calls');
    if (finished === 'stop' && (toolIndexes.size || !blocks.get('text')?.value.text))
      throw new Error('Invalid final answer');
    for (const {index, value} of blocks.values()) {
      if (value.type === 'tool-call') {
        const args = JSON.parse(value.arguments);
        if (!args || Array.isArray(args) || typeof args !== 'object') throw new Error('Invalid tool arguments');
      }
      yield {type: 'block-end', index, block: value};
    }
    yield {type: 'finish', reason: {kind: finished === 'tool_calls' ? 'tool-calls' : 'stop'}};
  } catch (error) {
    yield {type: 'finish', reason: {kind: options.signal?.aborted ? 'aborted' : 'error', failure: {
      code: signal.aborted ? 'TIMEOUT' : 'TRANSPORT',
      message: options.signal?.aborted ? 'DeepBridge request cancelled.' :
        idleExpired ? 'DeepBridge stream stopped producing data; the turn failed explicitly. No tools or uncertain requests were replayed.' :
        signal.aborted ? 'DeepBridge request deadline exceeded; outcome was not replayed.' :
        'DeepBridge transport ended without a validated complete response; outcome was not replayed.',
    }}};
  } finally { clearTimeout(idleTimer); controller.abort(); }
}
