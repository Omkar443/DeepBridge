// Read-only counts and provenance only. Never prints source, prompts or credentials.
import {DatabaseSync} from 'node:sqlite';
import {readdirSync} from 'node:fs';
import {join, resolve} from 'node:path';
import {homedir} from 'node:os';
import {wireRequest} from '../harness/project-memory/store.mjs';
const entry = process.env.SEEKBRIDGE_DSH_ENTRY;
const {Session} = await import(resolve(entry, '../../node_modules/@deepseek-ai/dsh-session/lib/index.js'));
for (const dir of readdirSync(join(homedir(), '.local/share/deepbridge/projects'))) {
  const db = new DatabaseSync(join(homedir(), '.local/share/deepbridge/projects', dir, 'project.sqlite'), {readOnly:true});
  try {
    const row = db.prepare('SELECT session FROM cursors ORDER BY next DESC LIMIT 1').get();
    if (!row) continue;
    const events = db.prepare('SELECT json FROM events WHERE session=? ORDER BY seq').all(row.session).map(r=>JSON.parse(r.json));
    const session = Session.create(row.session, events);
    const header = events.findLast(e=>e.type==='request/header')?.data.header;
    if (!header) continue;
    const wire = wireRequest({messages:session.deriveMessages(),tools:header.tools,maxTokens:header.config.maxTokens});
    console.log(JSON.stringify({events:events.length, toolsChars:JSON.stringify(wire.tools).length,
      messages:wire.messages.map(m=>({role:m.role,chars:m.content?.length,calls:m.tool_calls?.length||0})),
      handoffs:events.filter(e=>e.type==='compaction/summary').slice(-12).map(e=>({seq:e.seq,chars:JSON.stringify(e.data.summary).length,shadowed:e.data.shadowedSeqs?.length})),
      pins:events.filter(e=>e.type==='user/message' && (e.data.message??e.data).source?.kind==='user').map(e=>({seq:e.seq,chars:JSON.stringify(e.data).length})),
      records:db.prepare('SELECT revision,length(json) AS chars FROM records').all()}));
  } finally {db.close();}
}
