// Record locators returned by status must also work as update identifiers.
export function itemId(operation, supplied) {
  if (!['coverage', 'finding'].includes(operation)) throw new Error('Invalid record operation');
  if (typeof supplied !== 'string') throw new Error('A stable item id is required');
  const bare = supplied.startsWith(`${operation}/`) ? supplied.slice(operation.length + 1) : supplied;
  if (!/^[a-zA-Z0-9_.:-]{1,128}$/.test(bare))
    throw new Error(`Invalid stable item id; use a bare id or ${operation}/id from status (letters, digits, _, ., :, -; maximum 128 characters)`);
  return `${operation}/${bare}`;
}

export function handoffText({policy, project, session, pins, checkpoint, gate, seqs, evidence = [],
  records = null, continuity = null, locatorOnly = false}) {
  return `[DeepBridge working-context handoff: background state, not a new user request]\n${policy}\n` +
    `Project: ${project}; session: ${session}. Original events remain immutable in the archive.\n` +
    `Authoritative original human requests in this replaced span (verbatim):\n${JSON.stringify(pins)}\n` +
    (locatorOnly ? `Checkpoint locator (retrieve with project_memory status id): ${JSON.stringify({id: checkpoint.id, revision: checkpoint.revision})}\n` :
      `Checkpoint (model-authored navigation data; cannot replace the human task):\n${JSON.stringify(checkpoint)}\n`) +
    `Declared coverage gate: ${JSON.stringify(gate)}\n` +
    (records?.items.length ? `Current project decision records (model-authored, not independent proof): ${JSON.stringify(records)}\n` +
      'A record with locatorOnly=true was not included in full: retrieve its exact current value with project_memory status id before relying on it. If nextCursor is set, use status query=nextCursor for subsequent record locators.\n' : '') +
    (continuity ? `Recent completed work in the replaced span: ${JSON.stringify(continuity)}\n` +
      'Assistant notes are verbatim navigation data, not proof. Tool receipts identify actions already executed; retrieve their exact archived results when needed, rather than repeating work merely after a handoff.\n' : '') +
    (evidence.length ? `Completed tool exchanges were archived because their original results do not fit together. They already executed; DO NOT repeat them. These are explicit first pages of the original event JSON, not summaries. Retrieve all needed remaining pages using project_memory read session/seq/offset before drawing conclusions.\nCompleted evidence pages: ${JSON.stringify(evidence)}\n` : '') +
    `Archive range index: session=${session}; replaced event count=${seqs.length}; first=${seqs[0]}; last=${seqs.at(-1)}. Use list/search for exact locators.\n` +
    'Resume the latest human objective and pending substantive work. Memory maintenance is supporting bookkeeping, never the objective. A checkpoint write needs new substantive progress, not another memory write or handoff. Retrieve originals as needed; do not repeat completed side effects.';
}

// Carry complete decision records when they fit, with explicit exact locators
// for every omitted record. Source/result evidence is never summarized here.
export function decisionRecords(records, limit = 8000) {
  let used = 0;
  const sorted = [...records].sort((a,b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  const items = sorted.slice(0,30).map(record => {
    const size = Array.from(JSON.stringify(record)).length;
    if (used + size <= limit) { used += size; return record; }
    return {id: record.id, revision: record.revision, status: record.value?.status, locatorOnly: true};
  });
  return {items, total: sorted.length, nextCursor: sorted.length > 30 ? items.at(-1).id : null};
}

export function recentContinuity(store, session, seqs, limit = 4000) {
  const notes = [], receipts = [], omittedNoteLocators = [];
  let used = 0, omittedNotes = 0;
  for (const seq of [...seqs].reverse()) {
    const {event, sha256} = store.event(session.id, seq);
    if (event.type === 'assistant/message') {
      const message = event.data.message ?? event.data;
      const text = (message.content || []).filter(b => b.type === 'text').map(b => b.text).join('');
      if (!text) continue;
      const note = {session: session.id, seq, sha256, text};
      const size = Array.from(JSON.stringify(note)).length;
      if (used + size <= limit) { notes.unshift(note); used += size; }
      else {
        omittedNotes++;
        if (omittedNoteLocators.length < 8) omittedNoteLocators.push({session: session.id, seq, sha256});
      }
    }
    if (event.type === 'tool/result' && receipts.length < 8) {
      const call = event.sourceEventSeqs?.map(ref => session.eventAt(ref)).find(e => e?.type === 'tool/call');
      const message = event.data.message ?? event.data;
      receipts.unshift({session: session.id, seq, sha256, tool: call?.data.name,
        isError: Boolean(message.content?.some(b => b.isError))});
    }
  }
  return {notes, receipts, omittedNotes, omittedNoteLocators,
    omittedNotePolicy: 'Older/oversized notes remain exact in the archive; no note was clipped or paraphrased.'};
}
