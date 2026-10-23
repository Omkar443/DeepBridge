import {createHash} from 'node:crypto';

export const SEARCH_GUIDANCE = 'Web search uses a separate official DeepSeek API credential. Browser login and the SeekBridge local key cannot authorize it. Configure a valid official key privately in Harness Settings > Models > DeepSeek (never put the base URL in the API key field). Otherwise record web search as blocked, continue independent local research or direct URL fetches, and do not claim missing web evidence was verified. Do not repeat search until credentials or endpoint change.';

// Only credential/route fingerprints survive a call; secret values are not retained.
export function searchGuard(makeError) {
  const blocked = new Set();
  return async (options, run, signal) => {
    signal?.throwIfAborted();
    const key = options.apiKey || await options.resolveApiKey?.();
    signal?.throwIfAborted();
    if (!key) throw makeError(`Web search credential missing. ${SEARCH_GUIDANCE}`, 'WEB_PROVIDER_CREDENTIAL_MISSING');
    if (/^\s*(?:https?:\/\/|\S+\/v1\s*$)/i.test(key))
      throw makeError(`Web search API key is a URL, not an API credential; no search request was sent. ${SEARCH_GUIDANCE}`, 'WEB_PROVIDER_CREDENTIAL_INVALID');
    const fingerprint = createHash('sha256').update(JSON.stringify([options.baseURL, key])).digest('hex');
    if (blocked.has(fingerprint))
      throw makeError(`Web search authentication is still blocked for these credentials; no repeated request was sent. ${SEARCH_GUIDANCE}`, 'WEB_PROVIDER_AUTH_BLOCKED');
    try { return await run({...options, apiKey: key}); }
    catch (error) {
      if (/HTTP (?:401|403)\b/.test(error.message || '')) {
        // Bound cache size without storing secrets or locking out a rotated key.
        if (blocked.size >= 64) blocked.delete(blocked.values().next().value);
        blocked.add(fingerprint);
        throw makeError(`Web search provider rejected authentication. ${SEARCH_GUIDANCE}`, 'WEB_PROVIDER_AUTH_BLOCKED');
      }
      throw error;
    }
  };
}
