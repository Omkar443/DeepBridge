// One latest-snapshot mailbox: slow Python/client consumers cannot accumulate snapshots.
({assistant, stopSelector, sendSelector, finishedSelector, stableMs, completionConfirmMs, patterns, alerts,
  challenge, auth, input, runId, maxChars, jsonEnvelope, reasoningSelector, maxReasoningChars,
  bufferContent, replaceRejected, submittedPrompt}) => {
  window.__gatewayObserver?.close();
  const baseline = Math.max(0, document.querySelectorAll(assistant).length - (replaceRejected ? 1 : 0));
  const reasoningBaseline = document.querySelectorAll(reasoningSelector).length;
  const userSelector = '[data-role="user"], [data-message-author-role="user"], .ds-user-message, .ds-message';
  const isUser = el => !el.matches(assistant) && !el.querySelector(assistant) &&
    !el.matches(reasoningSelector) && !el.querySelector(reasoningSelector);
  const userText = el => {
    const copy=el.cloneNode(true);
    copy.querySelectorAll('button,[role="button"],svg,textarea,.ds-tooltip,[role="tooltip"]')
      .forEach(node=>node.remove());
    return copy.textContent.replace(/\s+/g,' ').trim();
  };
  // Virtual lists reuse connected nodes for DIFFERENT messages. Identity alone
  // cannot say that a node still represents the old user turn.
  const normalizedPrompt = typeof submittedPrompt === 'string' ? submittedPrompt.replace(/\s+/g,' ').trim() : null;
  // Only rows already equal to THIS prompt need exclusion. Do not retain every
  // historical string or strongly own rows that native virtualization unmounts.
  const {hadOldUsers, oldSamePrompt} = (() => {
    const rows=[...document.querySelectorAll(userSelector)].filter(isUser);
    return {hadOldUsers:rows.length>0,
      oldSamePrompt:new WeakSet(rows.filter(el=>normalizedPrompt && userText(el)===normalizedPrompt))};
  })();
  let userAnchor = null;
  let anchorEstablished = false;
  function locateUser() {
    if (!normalizedPrompt) return;
    if (userAnchor?.isConnected && isUser(userAnchor) && userText(userAnchor) === normalizedPrompt) return;
    userAnchor = null;
    const candidates = [...document.querySelectorAll(userSelector)].filter(el => {
      if (!isUser(el) || (!replaceRejected && oldSamePrompt.has(el))) return false;
      return userText(el) === normalizedPrompt;
    });
    if (candidates.length) {
      userAnchor = candidates[candidates.length-1];
      anchorEstablished = true;
    }
  }
  const currentCandidates = (selector, count) => {
    const nodes = [...document.querySelectorAll(selector)];
    if (userAnchor?.isConnected) {
      const nextUsers=[...document.querySelectorAll(userSelector)].filter(el=>isUser(el) &&
        !!(userAnchor.compareDocumentPosition(el)&Node.DOCUMENT_POSITION_FOLLOWING));
      return nodes.filter(el=>
        !!(userAnchor.compareDocumentPosition(el)&Node.DOCUMENT_POSITION_FOLLOWING) &&
        !nextUsers.some(user=>!!(user.compareDocumentPosition(el)&Node.DOCUMENT_POSITION_FOLLOWING)));
    }
    // After a real user anchor disappears, mounted-row counts cannot identify
    // this response. Wait for its exact row; never adopt a historical answer.
    return anchorEstablished || (normalizedPrompt && hadOldUsers) ? [] : nodes.slice(count);
  };
  let target = null, textObserver = null, timer = null, closed = false;
  let reasoningTarget = null, reasoningObserver = null, reasoning = '';
  let previous = '', lastChange = performance.now(), sawBusy = false, inflight = false;
  let pending = null, sequence = 0, contentRevision = 0, reasoningRevision = 0;
  let terminal = false;
  let latestEvent = null, deliveryFailures = 0, recoveryScrolls = 0;
  let idleSince = null;
  const visible = el => {
    if (!el || getComputedStyle(el).visibility === 'hidden') return false;
    const box = el.getBoundingClientRect(); return box.width > 0 && box.height > 0;
  };
  const name = el => el.getAttribute('aria-label') || el.getAttribute('title') || el.innerText || '';
  const buttons = () => [...document.querySelectorAll('button, [role="button"]')];
  const control = (selector, pattern, scope = document) =>
    (selector && [...scope.querySelectorAll(selector)].some(visible)) ||
    (pattern && [...scope.querySelectorAll('button, [role="button"]')].some(
      el => visible(el) && new RegExp(pattern, 'i').test(name(el).trim())));
  const frequencyPattern = /^Messages too frequent\.?\s*Try again later\.?$/i;
  const frequencyWarnings = () => [...document.querySelectorAll(
    alerts + ', [data-role="submission-error"], [data-testid="message-error"], .ds-message-error, .ds-message *')]
    .filter(el => visible(el) && frequencyPattern.test(el.innerText?.trim() || '') &&
      (!el.closest('.ds-markdown, .ds-think-content, .ds-user-message, [data-role="user"], [data-message-author-role="user"]') || el.matches(alerts)));
  const oldWarnings = new Set(replaceRejected ? frequencyWarnings() : []);
  let warningsCleared = !oldWarnings.size;
  async function flush() {
    if (inflight || !pending || closed) return;
    inflight = true;
    const item = pending;
    pending = null;
    try { await window.gatewaySnapshot(item); }
    catch { deliveryFailures++; } // The bounded pull path can recover this exact snapshot.
    finally { inflight = false; if (pending && !closed) void flush(); }
  }
  function publish(type, text, error = null) {
    if (terminal) return;
    terminal = type === 'done' || type === 'error';
    pending = latestEvent = {type, text: bufferContent && type !== 'done' ? '' : text, reasoning,
      content_revision: contentRevision, reasoning_revision: reasoningRevision,
      error, sequence: ++sequence, run_id: runId,
      rejected: ['message_frequency_rejected', 'chat_exhausted'].includes(error) && !previous && !reasoning &&
        !control(stopSelector, '^(Stop|Stop generating|Stop generation|停止|停止生成)$') &&
        !currentCandidates(reasoningSelector, reasoningBaseline).some(el => el.innerText.trim()) &&
        !currentCandidates(assistant, baseline).some(el =>
          el.innerText.trim() && !frequencyPattern.test(el.innerText.trim()))};
    if(type === 'done' && anchorEstablished) {
      // A public virtual list may expose only its tail. Retain proof of our own
      // completed turn separately from the observer that the next Send replaces.
      const completedText=text, completedPrompt=normalizedPrompt, completedUrl=location.href;
      window.__gatewayCompletedTurn={id:runId,
        snapshot:()=>({id:runId,prompt:completedPrompt,text:completedText}), matches() {
        if(location.href !== completedUrl) return false;
        const answers=[...document.querySelectorAll(assistant)]
          .filter(el=>!el.parentElement?.closest(assistant) && visible(el));
        const users=[...document.querySelectorAll(userSelector)].filter(el=>isUser(el) && visible(el));
        const answer=answers.at(-1), user=users.at(-1);
        if(!answer || !user || !(user.compareDocumentPosition(answer)&Node.DOCUMENT_POSITION_FOLLOWING)) return false;
        const code=jsonEnvelope ? answer.querySelectorAll('pre code') : [];
        const pre=jsonEnvelope && !code.length ? answer.querySelectorAll('pre') : [];
        const raw=code.length===1 ? code[0].textContent : pre.length===1 ? pre[0].textContent : null;
        const value=jsonEnvelope && raw !== null && /^\s*[{[]/.test(raw) ? raw : answer.innerText;
        if(value !== completedText) return false;
        const source=userText(user);
        return source === completedPrompt || (source.length >= 128 && completedPrompt.length > source.length &&
          source.slice(0,128) === completedPrompt.slice(0,128));
      }};
    }
    void flush();
  }
  function serviceError() {
    if (![...document.querySelectorAll(input)].some(visible) &&
        /^403 ERROR$/i.test(document.querySelector('h1')?.innerText.trim() || '') &&
        /Generated by cloudfront/i.test(document.body?.innerText || '')) return 'upstream_access_denied';
    if ([...document.querySelectorAll(challenge)].some(visible)) return 'service_challenge';
    if ([...document.querySelectorAll(auth)].some(visible)) return 'authentication_required';
    const warnings = frequencyWarnings();
    if (!warnings.length) warningsCleared = true;
    if (warnings.some(el => !oldWarnings.has(el) || warningsCleared || sawBusy)) return 'message_frequency_rejected';
    for (const el of document.querySelectorAll(alerts)) {
      if (!visible(el)) continue;
      for (const [kind, pattern] of Object.entries(patterns)) {
        if (kind === 'chat_exhausted' && el.closest(
          '.ds-message,[data-role="user"],[data-role="assistant"],pre')) continue;
        if (replaceRejected && kind === 'rate_limited' && frequencyPattern.test(el.innerText.trim()) &&
            !warningsCleared && !sawBusy && oldWarnings.has(el)) continue;
        if (new RegExp(pattern, 'i').test(el.innerText)) return kind;
      }
    }
    return null;
  }
  function scan() {
    if (closed || terminal) return;
    clearTimeout(timer);
    locateUser();
    sawBusy ||= control(stopSelector, '^(Stop|Stop generating|Stop generation|停止|停止生成)$');
    const error = serviceError();
    if (error) { publish('error', previous, error); return; }
    const thinking = currentCandidates(reasoningSelector, reasoningBaseline);
    const nextThinking = thinking.length ? thinking[thinking.length - 1] : null;
    if (nextThinking !== reasoningTarget) {
      reasoningObserver?.disconnect();
      reasoningTarget = nextThinking;
      if (reasoningTarget) {
        reasoningObserver = new MutationObserver(scan);
        reasoningObserver.observe(reasoningTarget, {childList: true, subtree: true, characterData: true});
      }
    }
    // Keep the cumulative text if a finished thinking panel is collapsed/unmounted.
    const thought = reasoningTarget && visible(reasoningTarget) ? reasoningTarget.innerText : null;
    if (thought !== null && thought.length > maxReasoningChars) {
      publish('error', previous, 'response_too_large'); return;
    }
    if (thought !== null && thought !== reasoning && !reasoning.startsWith(thought)) {
      reasoning = thought;
      reasoningRevision++;
      lastChange = performance.now();
      publish('text', previous);
    }
    const candidates = currentCandidates(assistant, baseline);
    const next = candidates.length ? candidates[candidates.length - 1] : null;
    if (next !== target) {
      textObserver?.disconnect();
      target = next;
      if (target) {
        textObserver = new MutationObserver(scan);
        textObserver.observe(target, {childList: true, subtree: true, characterData: true});
      }
    }
    const busy = control(stopSelector, '^(Stop|Stop generating|Stop generation|停止|停止生成)$');
    sawBusy ||= busy;
    if (busy) idleSince = null;
    if (!target) return;
    // A broad assistant override must not leak thinking into final content.
    if (target.matches(reasoningSelector) || target.querySelector(reasoningSelector)) return;
    // Markdown prose consumes backslash escapes. A single code block preserves
    // the JSON string bytes, without language headers or Copy button captions.
    const code = jsonEnvelope ? target.querySelectorAll('pre code') : [];
    const pre = jsonEnvelope && !code.length ? target.querySelectorAll('pre') : [];
    const codeText = code.length === 1 ? code[0].textContent :
      (pre.length === 1 ? pre[0].textContent : null);
    // Final prose can contain a Python/shell code example. Preserve the whole answer
    // unless the single code block actually contains a JSON envelope.
    const envelopeCode = codeText !== null && /^\s*[{[]/.test(codeText);
    const current = jsonEnvelope && envelopeCode ? codeText : target.innerText;
    if (replaceRejected && !warningsCleared && !sawBusy && frequencyPattern.test(current.trim())) return;
    // A streaming Markdown renderer can show only a language/copy toolbar before
    // inserting the code node. That toolbar is not response text and must not be streamed.
    if (jsonEnvelope && !envelopeCode &&
        /^(?:\s|json|Copy(?: code)?|复制(?:代码)?|```)*$/i.test(current)) return;
    if (current.length > maxChars) { publish('error', '', 'response_too_large'); return; }
    if (current !== previous) {
      previous = current;
      contentRevision++;
      lastChange = performance.now();
      publish('text', current);
    }
    const sendReady = (sendSelector && [...document.querySelectorAll(sendSelector)]
      .some(el => visible(el) && !el.disabled)) ||
      buttons().some(el => visible(el) && !el.disabled &&
        /^(Send|Send message|发送|发送消息)$/i.test(name(el).trim()));
    // Code-block Copy/Download controls exist while the model is still writing.
    // Only an explicitly configured completion control can supplement the observed
    // busy-to-idle composer transition. A toolbar is never a completion signal.
    const finished = finishedSelector && control(finishedSelector, '');
    // Require an actual completion signal, never mere text inactivity.
    if (current && !busy && ((sawBusy && sendReady) || finished)) {
      const now = performance.now();
      idleSince ??= now;
      // The composer can return to idle before animated code rendering catches up.
      // Confirm continuous idle as well as stable text. An unfinished JSON string
      // gets a longer render grace; strict Python validation still rejects genuine
      // malformed output, without guessing or repairing any arguments.
      let quietMs = Math.max(stableMs, completionConfirmMs);
      if (jsonEnvelope && envelopeCode) {
        try { JSON.parse(current); }
        catch { quietMs = Math.max(quietMs, 2000); }
      }
      const remaining = Math.max(quietMs - (now - lastChange),
                                completionConfirmMs - (now - idleSince));
      if (remaining > 0) timer = setTimeout(scan, remaining);
      else publish('done', current);
    } else idleSince = null;
  }
  const discovery = new MutationObserver(scan);
  discovery.observe(document.documentElement, {childList: true, subtree: true, characterData: true, attributes: true,
                                    attributeFilter: ['disabled', 'aria-label', 'class', 'style']});
  function status() {
    return {active: !closed, assistant_baseline: baseline,
      assistant_candidates: document.querySelectorAll(assistant).length,
      reasoning_baseline: reasoningBaseline,
      reasoning_candidates: document.querySelectorAll(reasoningSelector).length,
      has_target: !!target, has_reasoning_target: !!reasoningTarget,
      has_user_anchor: !!userAnchor?.isConnected,
      anchor_established: anchorEstablished,
      has_valid_user_anchor: !!userAnchor?.isConnected && isUser(userAnchor) && userText(userAnchor) === normalizedPrompt,
      current_assistant_candidates: currentCandidates(assistant, baseline).length,
      content_chars: previous.length, reasoning_chars: reasoning.length,
      saw_busy: sawBusy, busy: control(stopSelector,
        '^(Stop|Stop generating|Stop generation|停止|停止生成)$'),
      code_blocks: target ? target.querySelectorAll('pre').length : 0,
      sequence, delivery_failures: deliveryFailures, recovery_scrolls: recoveryScrolls,
      last_change_age_ms: Math.round(performance.now()-lastChange)};
  }
  window.__gatewayObserver = {status, completedReceipt(prompt, receipt) {
    // A local receipt is proof of THIS observed completed submission, not an
    // instruction from the model or a fresh interpretation of a collapsed row.
    return anchorEstablished && latestEvent?.type === 'done' &&
      String(submittedPrompt).replace(/\r\n?/g,'\n') === prompt &&
      latestEvent.text.trim() === receipt;
  }, async recover(expectedRun) {
    if (expectedRun !== runId || closed) return null;
    scan();
    // Bring the latest native rows into view only when response association was
    // lost. This changes viewport position, never the conversation or submission.
    if (!terminal && recoveryScrolls < 3 &&
        (!userAnchor?.isConnected || !target?.isConnected)) {
      const host=document.querySelector('.ds-virtual-list-visible-items');
      for(let scroll=host?.parentElement;scroll;scroll=scroll.parentElement) {
        if(/auto|scroll/.test(getComputedStyle(scroll).overflowY) &&
            scroll.scrollHeight > scroll.clientHeight+4) {
          if(scroll.scrollHeight-scroll.clientHeight-scroll.scrollTop > 4) {
            recoveryScrolls++;
            scroll.scrollTop=scroll.scrollHeight;
            await new Promise(resolve=>setTimeout(resolve,60));
            scan();
          }
          break;
        }
      }
    }
    return {event: latestEvent, status: status()};
  }, close() {
    closed = true; clearTimeout(timer); discovery.disconnect(); textObserver?.disconnect();
    reasoningObserver?.disconnect();
    pending = null;
    oldWarnings.clear();
    userAnchor = target = reasoningTarget = null;
  }};
  scan();
}
