import {wireRequest} from './store.mjs';
import {failureCode} from './transport.mjs';
import {setTimeout as pause} from 'node:timers/promises';

const failure = (message, code) => Object.assign(new Error(message), {code});

// Default handoff_chars == limit_chars: keep every fitting request in the
// current epoch. A lower explicitly configured watermark remains advisory.
export function needsHandoff(budget) {
  return !budget.fits || (budget.handoff_chars < budget.limit_chars &&
    budget.serialized_chars >= budget.handoff_chars);
}

// Read-only admission. Validation errors retain their meaning instead of
// becoming UNKNOWN; no failed preflight can submit a browser request.
export async function contextBudget(options, gateway, signal, fetchImpl = fetch,
    {onRecovery, timeoutMs = 10000, retryDelaysMs = [250, 750]} = {}) {
  let body;
  try {body=JSON.stringify(wireRequest(options));}
  catch(error) {throw failure(error.message,'INVALID_REQUEST');}
  const deadline = AbortSignal.any([signal ?? new AbortController().signal, AbortSignal.timeout(timeoutMs)]);
  const checkCancelled=()=>{
    if(signal?.aborted) throw failure('Context preflight cancelled; no browser request sent.','CANCELLED');
    if(deadline.aborted) throw failure('Context preflight timed out; no browser request sent.','TIMEOUT');
  };
  let result, lastError;
  // This endpoint only measures admission. Retrying it cannot submit a native
  // prompt or execute a tool. Model submissions retain their no-replay policy.
  for(let attempt=0;attempt<3;attempt++) {
    checkCancelled();
    let response;
    try {
      response=await fetchImpl(`${gateway}/internal/context-budget`,{
        method:'POST',headers:{'Content-Type':'application/json',
          Authorization:`Bearer ${process.env.SEEKBRIDGE_API_KEY || ''}`},body,signal:deadline,
      });
      result=await response.json();
    } catch(error) {
      checkCancelled();
      if(error instanceof SyntaxError)
        throw failure('Invalid context budget response; no browser request sent.','TRANSPORT');
      lastError=failure('Cannot reach context preflight after bounded recovery; no browser request sent.','TRANSPORT');
    }
    if(response && result !== undefined) {
      if(response.ok) break;
      const code=response.status===413 ? 'CONTEXT_WINDOW_EXCEEDED' :
        failureCode(response.status,result?.error?.code);
      const reason=typeof result?.error?.message==='string' ? result.error.message.slice(0,1000) :
        `Context preflight rejected the request (HTTP ${response.status}).`;
      lastError=failure(`${reason} No browser request sent.`,code);
      // Auth, rate limits, validation and storage errors need their real remedy.
      if(![502,503,504].includes(response.status) || code!=='TRANSPORT' ||
          ['service_challenge','upstream_access_denied'].includes(result?.error?.code)) throw lastError;
    }
    if(attempt===2) throw lastError;
    result=undefined;
    try {onRecovery?.({reason:'waiting_transport',attempt:attempt+1});} catch {}
    checkCancelled();
    try {await pause(retryDelaysMs[attempt] ?? 750,undefined,{signal:deadline});}
    catch {checkCancelled();throw lastError;}
  }
  const hasBytes = result && ('serialized_bytes' in result || 'limit_bytes' in result);
  const validBytes = !hasBytes || (Number.isSafeInteger(result.serialized_bytes) &&
    result.serialized_bytes >= 0 && Number.isSafeInteger(result.limit_bytes) && result.limit_bytes > 0);
  const validTimeout = !result || result.transport_timeout_ms === undefined ||
    (Number.isSafeInteger(result.transport_timeout_ms) && result.transport_timeout_ms > 0 &&
      result.transport_timeout_ms <= 2147483647);
  if (!result || !validBytes || !validTimeout ||
      (result.context_policy !== undefined && !['verbatim','archive'].includes(result.context_policy)) ||
      !Number.isSafeInteger(result.limit_chars) || result.limit_chars <= 0 ||
      !Number.isSafeInteger(result.serialized_chars) || result.serialized_chars < 0 ||
      !Number.isSafeInteger(result.handoff_chars) || result.handoff_chars < 1 ||
      result.handoff_chars > result.limit_chars || typeof result.fits !== 'boolean' ||
      result.fits !== (result.serialized_chars <= result.limit_chars &&
        (!hasBytes || result.serialized_bytes <= result.limit_bytes)))
    throw failure('Invalid context budget response; no browser request sent.', 'TRANSPORT');
  return result;
}
