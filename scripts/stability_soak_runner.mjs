// Isolated installed-Harness fixture. No live provider or target accounts.
import {createUserMessage} from '@deepseek-ai/dsh-llm';
import {installModelSelection} from '@deepseek-ai/dsh-agent';
import {writeFileSync, readFileSync, readdirSync} from 'node:fs';
import {join} from 'node:path';

export const name = 'stability-soak-runner';
export const inject = ['agents', 'sessions', 'agentPresets', 'agentDefaultModel'];
export function apply(ctx, config) {
  const exit = ctx.get('appExit');
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  const save = (name, value) => writeFileSync(join(config.work, name), JSON.stringify(value));
  let created = 0, disposed = 0;
  ctx.on('agent/created', () => {created++;});
  ctx.on('agent/disposed', () => {disposed++;});
  async function run() {
    await ctx.get('loader').await();
    const selection = ctx.agentDefaultModel.currentSelection();
    async function create(id) {
      return ctx.agents.create({sessionId: id, meta: {cwd: config.work},
        agentOptions: {provider: selection.provider, model: selection.model},
        setup: async agentCtx => {
          installModelSelection(agentCtx, {current: selection, assembled: undefined});
          await ctx.agentPresets.mount(agentCtx, 'standard');
        }});
    }
    const main = await create('soak-main');
    const started = Date.now(), deadline = started + config.seconds * 1000;
    let cycle = 0, completed = 0, expectedFailures = 0, auxiliaries = 0, reads = 0;
    try {
      while (Date.now() < deadline || cycle < 26) {
        cycle++;
        save('command.json', {cycle});
        let command;
        const commandDeadline = Date.now() + 90000;
        while (!command) {
          try { const item = JSON.parse(readFileSync(join(config.work, 'command-reply.json')));
            if (item.cycle === cycle) command = item;
          } catch {}
          if (Date.now() > commandDeadline) throw new Error('Soak coordinator did not acknowledge cycle');
          await wait(100);
        }
        const aux = cycle % 8 === 0 && !command.expectedFailure && !command.cancel;
        const handle = aux ? await create(`soak-aux-${++auxiliaries}`) : main;
        const agent = handle.agent, before = agent.session.seq;
        let prompt = cycle === 1 || aux ?
          `Synthetic cycle ${cycle}. On each continuation read marker.txt exactly once and report its first marker. No other tools.` :
          `Continue fixture cycle ${cycle}.`;
        if (command.multipart && cycle <= 13) prompt += '\nOriginal synthetic evidence. '.repeat(700);
        agent.followup(createUserMessage({content:[{type:'text',text:prompt}],source:{kind:'user'}}));
        const timer = command.cancel ? setTimeout(() => agent.cancel({kind:'user'}), 900) : null;
        try {
          let deadlineTimer;
          try { await Promise.race([agent.whenIdle(), new Promise((_, reject) => {
            deadlineTimer = setTimeout(() => reject(new Error('Soak turn did not settle')), 90000);
          })]); } finally {clearTimeout(deadlineTimer);}
        } finally {clearTimeout(timer);}
        await ctx.sessions.flush(agent.session);
        const events = agent.session.snapshotEvents(before, agent.session.seq);
        const end = events.filter(e=>e.type==='turn/end').at(-1);
        const calls = events.filter(e=>e.type==='tool/call');
        if (calls.some(e=>e.data.name!=='read') || calls.length>1)
          throw new Error('Unexpected or duplicate tool dispatch');
        reads += calls.length;
        if (command.expectedFailure || command.cancel) {
          if (end?.data.reason.kind === 'completed') throw new Error('Injected failure unexpectedly completed');
          expectedFailures++;
        } else {
          if (end?.data.reason.kind !== 'completed' || calls.length !== 1)
            throw new Error(`Synthetic turn failed: ${JSON.stringify(end?.data.reason)}`);
          completed++;
        }
        if (aux) await handle.dispose();
        global.gc?.();
        save('runner-status.json', {cycle, completed, expectedFailures, auxiliaries, reads,
          elapsedSeconds:(Date.now()-started)/1000, rss:process.memoryUsage().rss,
          heapUsed:process.memoryUsage().heapUsed, handles:readdirSync('/proc/self/fd').length,
          activeAgents:created-disposed, createdAgents:created, disposedAgents:disposed,
          phase:'idle', reason:end?.data.reason.kind});
        await wait(config.intervalMs ?? 5000);
      }
      save('runner-result.json', {passed:true, cycle, completed, expectedFailures, auxiliaries, reads,
        elapsedSeconds:(Date.now()-started)/1000, multiHour:config.seconds>=7200});
    } finally {await main.dispose();}
    exit(0);
  }
  run().catch(error => {save('runner-result.json', {passed:false,error:String(error.message)});exit(1);});
}
