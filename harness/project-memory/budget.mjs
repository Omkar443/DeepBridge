import {wireRequest} from './store.mjs';
import {failureCode} from './transport.mjs';

const failure = (message, code) => Object.assign(new Error(message), {code});

// Default handoff_chars == limit_chars: keep every fitting request in the
// current epoch. A lower explicitly configured watermark remains advisory.
export function needsHandoff(budget) {
  return !budget.fits || (budget.handoff_chars < budget.limit_chars &&
    budget.serialized_chars >= budget.handoff_chars);
}

// Read-only admission. Validation errors retain their meaning instead of
// becoming UNKNOWN; no failed preflight can submit a browser request.
export async function contextBudget(options, gateway, signal, fetchImpl = fetch) {
  let response;
  const deadline = AbortSignal.any([signal ?? new AbortController().signal, AbortSignal.timeout(10000)]);
  try {
    response = await fetchImpl(`${gateway}/internal/context-budget`, {
      method: 'POST', headers: {'Content-Type': 'application/json',
        Authorization: `Bearer ${process.env.SEEKBRIDGE_API_KEY || ''}`},
      body: JSON.stringify(wireRequest(options)), signal: deadline,
    });
  } catch (error) {
    if (signal?.aborted) throw failure('Context preflight cancelled; no browser request sent.', 'CANCELLED');
    if (deadline.aborted) throw failure('Context preflight timed out; no browser request sent.', 'TIMEOUT');
    // Projection errors are request errors; transport failures are transient.
    const projection = /preflight supports text only|Unsupported tool result block/.test(error.message || '');
    throw failure(projection ? error.message : 'Cannot reach context preflight; no browser request sent.',
      projection ? 'INVALID_REQUEST' : 'TRANSPORT');
  }
  const result = await response.json().catch(() => null);
  if (!response.ok) {
    const code = response.status === 413 ? 'CONTEXT_WINDOW_EXCEEDED' :
      failureCode(response.status, result?.error?.code);
    const reason = typeof result?.error?.message === 'string' ? result.error.message.slice(0, 1000) :
      `Context preflight rejected the request (HTTP ${response.status}).`;
    throw failure(`${reason} No browser request sent.`, code);
  }
  const hasBytes = result && ('serialized_bytes' in result || 'limit_bytes' in result);
  const validBytes = !hasBytes || (Number.isSafeInteger(result.serialized_bytes) &&
    result.serialized_bytes >= 0 && Number.isSafeInteger(result.limit_bytes) && result.limit_bytes > 0);
  if (!result || !validBytes || !Number.isSafeInteger(result.limit_chars) || result.limit_chars <= 0 ||
      !Number.isSafeInteger(result.serialized_chars) || result.serialized_chars < 0 ||
      !Number.isSafeInteger(result.handoff_chars) || result.handoff_chars < 1 ||
      result.handoff_chars > result.limit_chars || typeof result.fits !== 'boolean' ||
      result.fits !== (result.serialized_chars <= result.limit_chars &&
        (!hasBytes || result.serialized_bytes <= result.limit_bytes)))
    throw failure('Invalid context budget response; no browser request sent.', 'TRANSPORT');
  return result;
}
