// Read-only diagnosis: replay archived surface and measure it without browser I/O.
// Prints only validation metadata; never prints source, messages or credentials.
import {DatabaseSync} from 'node:sqlite';
import {readFileSync, readdirSync} from 'node:fs';
import {join, resolve} from 'node:path';
import {homedir} from 'node:os';
import {spawnSync} from 'node:child_process';
import {wireRequest} from '../harness/project-memory/store.mjs';

const entry = process.env.SEEKBRIDGE_DSH_ENTRY;
if (!entry) throw new Error('SEEKBRIDGE_DSH_ENTRY is required');
const {Session} = await import(resolve(entry, '../../node_modules/@deepseek-ai/dsh-session/lib/index.js'));
const archiveRoot = join(homedir(), '.local/share/deepbridge/projects');
for (const directory of readdirSync(archiveRoot)) {
  const db = new DatabaseSync(join(archiveRoot, directory, 'project.sqlite'), {readOnly: true});
  try {
    const sessions = db.prepare('SELECT session,next FROM cursors ORDER BY next DESC LIMIT 2').all();
    for (const row of sessions) {
      const events = db.prepare('SELECT json FROM events WHERE session=? ORDER BY seq').all(row.session)
        .map(r => JSON.parse(r.json));
      const session = Session.create(row.session, events);
      const header = events.findLast(e => e.type === 'request/header')?.data.header;
      if (!header) continue;
      const wire = wireRequest({messages: session.deriveMessages(), tools: header.tools,
        maxTokens: header.config.maxTokens});
      const key = readFileSync('.data/seekbridge-api-key', 'utf8').trim();
      const response = await fetch('http://127.0.0.1:8002/internal/context-budget', {
        method: 'POST', headers: {'Content-Type': 'application/json', Authorization: `Bearer ${key}`},
        body: JSON.stringify(wire), signal: AbortSignal.timeout(10000),
      });
      const data = await response.json();
      const validation = response.ok ? null : spawnSync('python3', ['-c',
        'import sys,json; from app.protocol.schemas import ChatRequest; from pydantic import ValidationError; v=json.load(sys.stdin)\ntry: ChatRequest(**v)\nexcept ValidationError as e: print(json.dumps([{ "type":x["type"],"loc":x["loc"],"rule":next((r for r in ["Only assistant messages can contain tool calls","Only assistant messages can contain reasoning_content","Tool results require tool_call_id","tool_call_id belongs to tool results","Unmatched or duplicate tool result","Missing tool results before next message","Missing tool results","Harness requests must end with user or tool results","Message content cannot be empty","Duplicate tool call IDs","Function arguments must be a JSON object"] if r in x["msg"]),None)} for x in e.errors(include_input=False,include_context=False)]))'],
        {input: JSON.stringify(wire), encoding: 'utf8'});
      console.log(JSON.stringify({events: events.length, messages: wire.messages.length,
        tools: wire.tools?.length, status: response.status, budget: response.ok ? data : undefined,
        error: response.ok ? undefined : data.error,
        validation: validation?.status === 0 ? JSON.parse(validation.stdout || 'null') : undefined}));
      if (!response.ok) console.log(JSON.stringify({messageShape: wire.messages.map((m, index) => ({index,
        role: m.role, calls: m.tool_calls?.length || 0, textChars: m.content?.length || 0,
        toolResult: Boolean(m.tool_call_id)}))}));
      if (!response.ok) console.log(JSON.stringify({unusualNodes: session.surface.nodes.flatMap(seq => {
        const event = session.eventAt(seq), m = session.deriveEventMessage(event);
        return m?.role !== 'assistant' && m?.content.some(b => b.type === 'tool-call') ? [{seq,
          eventType: event.type, role: m.role, sourceKind: m.source?.kind,
          sourceKeys: Object.keys(m.source || {}), blockTypes: m.content.map(b => b.type)}] : [];
      })}));
    }
  } finally { db.close(); }
}
