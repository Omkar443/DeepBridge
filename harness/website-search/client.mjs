import {createHash} from 'node:crypto';
export function searchProvider(config, currentInitiator, WebError = Error, fetch = globalThis.fetch) {
  if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(config?.gateway || ''))
    throw new Error('Website search requires the owned loopback gateway');
  return {id: 'deepbridge-website', available: () => true,
    async search(request, signal) {
      const owner = currentInitiator();
      const session = owner?.session;
      const identity = session?.id && session.header?.cwd ?
        createHash('sha256').update(JSON.stringify([session.header.cwd, session.id])).digest('hex') : null;
      const response = await fetch(`${config.gateway}/internal/web-search`, {
        method: 'POST', headers: {'Content-Type': 'application/json',
          Authorization: `Bearer ${process.env.SEEKBRIDGE_API_KEY || ''}`,
          ...(identity ? {'x-deepbridge-session': identity} : {})},
        body: JSON.stringify({query: request.query, max_results: Math.min(request.maxResults || 5, 10)}),
        signal: AbortSignal.any([signal || new AbortController().signal, AbortSignal.timeout(config.requestTimeoutMs ?? 1530000)]),
      });
      if (!response.ok) {
        const status = response.status;
        const code = [401, 403].includes(status) ? 'WEB_PROVIDER_AUTH_BLOCKED' : 'WEB_PROVIDER_ERROR';
        const wait = response.headers.get('Retry-After');
        const cooldown = /^\d+$/.test(wait || '') ? ` Wait at least ${wait} seconds.` : '';
        throw new WebError(`DeepBridge website search failed (HTTP ${status}).${cooldown} Inspect normal website login/verification or gateway diagnostics. No search evidence was fabricated; automatic resends are bounded and require confirmed rejection before any output.`, code);
      }
      const result = await response.json();
      if (result.provider !== 'deepbridge-website' || !Array.isArray(result.sources) ||
          !result.sources.length || typeof result.content !== 'string')
        throw new WebError('Website search returned no observable native sources; do not treat the search as verified.', 'WEB_PROVIDER_ERROR');
      return result;
    }};
}
