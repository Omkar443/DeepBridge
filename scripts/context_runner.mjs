// Test runner only: uses the same preset-aware factory setup as Web sessions.
import {createUserMessage} from '@deepseek-ai/dsh-llm';
import {installModelSelection} from '@deepseek-ai/dsh-agent';
import {randomUUID} from 'node:crypto';
import {writeFileSync} from 'node:fs';
export const name = 'context-test-runner';
export const inject = ['agents', 'sessions', 'agentPresets', 'agentDefaultModel'];
export function apply(ctx, config) {
  const exit = ctx.get('appExit');
  async function run() {
    await ctx.get('loader').await();
    const selection = ctx.agentDefaultModel.currentSelection();
    const id = config.sessionId || `context-test-${randomUUID()}`;
    const handle = await ctx.agents.create({sessionId: id, meta: {cwd: process.cwd()},
      agentOptions: {provider: selection.provider, model: selection.model},
      setup: async agentCtx => {
        installModelSelection(agentCtx, {current: selection, assembled: undefined});
        await ctx.agentPresets.mount(agentCtx, 'standard');
      }});
    const {agent} = handle;
    // Custom drivers own the SDK's initiator boundary for their full foreground lifetime.
    await ctx.agents.withInitiator(agent, async()=>{
      agent.followup(createUserMessage({content: [{type: 'text', text: config.task}], source: {kind: 'user'}}));
      await agent.whenIdle();
    });
    await ctx.sessions.flush(agent.session);
    const events = agent.session.snapshotEvents(0, agent.session.seq);
    const end = events.filter(e => e.type === 'turn/end').at(-1);
    if (config.reportPath) writeFileSync(config.reportPath, JSON.stringify({
      completed: end?.data.reason.kind === 'completed',
      recoveryNotices:events.filter(event=>event.type==='deepbridge/recovery').length,
      reasonKind: end?.data.reason.kind,
      failureCode: end?.data.reason.error?.code,
      handoffs: events.filter(e => e.type === 'compaction/end' && !e.data.error).length,
      searchCalls: events.filter(e => e.type === 'tool/call' && e.data.name === 'web_search').length,
      readCalls: events.filter(e => e.type === 'tool/call' && e.data.name === 'read').length,
      sourceReadCalls: events.filter(e => e.type === 'tool/call' && e.data.name === 'source_read').length,
      targetCalls: events.filter(e => e.type === 'tool/call' && e.data.name === 'target_browser').length,
      skillCalls: config.recordSkills ? events.filter(e => e.type === 'tool/call' && e.data.name === 'skill').length : undefined,
      loadedSkills: config.recordSkills ? events.filter(e => e.type === 'tool/result')
        .flatMap(e => [...JSON.stringify(e).matchAll(/<skill_content name=\\?"([a-z0-9-]+)\\?"/g)].map(match=>match[1])) : undefined,
      webAuditLoaded: config.recordSkills ? events.some(e => e.type === 'tool/result' &&
        JSON.stringify(e).includes('Establish an evidence-based work queue')) : undefined,
      maximumParallelCalls: Math.max(0, ...events.filter(e => e.type === 'assistant/message')
        .map(e => e.data.message.content.filter(b => b.type === 'tool-call').length)),
      progressNotes: config.recordProgress ? events.filter(e => e.type === 'assistant/message')
        .slice(0,-1).map(e => e.data.message.content.filter(b => b.type === 'text')
          .map(b => b.text).join('')).filter(Boolean) : undefined,
      results: events.filter(e => e.type === 'tool/result').map(e => ({
        seq: e.seq, chars: JSON.stringify(e).length,
        pythonSourcePresent: /https:\/\/docs\.python\.org\/[^\s"\\]*csv/.test(JSON.stringify(e)),
      })),
    }));
    const answer = events.filter(e => e.type === 'assistant/message').at(-1)?.data.message.content
      .filter(b => b.type === 'text').map(b => b.text).join('') || '';
    process.stdout.write(answer + '\n');
    if (end?.data.reason.kind !== 'completed') process.stderr.write(JSON.stringify(end?.data.reason) + '\n');
    exit(end?.data.reason.kind === 'completed' ? 0 : 1);
  }
  run().catch(error => { process.stderr.write(error.stack + '\n'); exit(1); });
}
