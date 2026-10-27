export const noticeLabels = Object.freeze({
  invalid_tool_response:'Correcting the response format; no unvalidated tools were executed.',
  network_wait_existing_response:'Waiting for the existing response after a network stall; the prompt was not resent.',
  message_frequency_rejected:'Waiting for the account cooldown after a confirmed rejection.',
  chat_exhausted:'Replacing a chat that the website reported as exhausted.',
  context_transfer_reconstruct:'Reconstructing an interrupted context transfer before task activation.',
  context_transfer_part:'Delivering the next verified context part before task activation.',
  context_transfer_activate:'Context delivery finished; activating the pending task.',
  waiting_verification:'Waiting for normal website verification.',
  waiting_login:'Waiting for normal website login.',
  waiting_transport:'Waiting for the owned browser transport to recover.',
  account_cooldown:'Waiting for the saved account cooldown.',
  working_context_handoff:'Archiving completed evidence to fit the working context.',
});
export function recoveryNotice(value) {
  if (!value || !Object.hasOwn(noticeLabels,value.reason) ||
      !Number.isSafeInteger(value.attempt) || value.attempt < 1 ||
      value.attempt > (value.reason==='context_transfer_part' ? 512 :
        value.reason==='context_transfer_activate' ? 513 : 128)) return null;
  return {reason:value.reason,attempt:value.attempt};
}
export function publishRecovery(agent,value) {
  const notice=recoveryNotice(value);
  if (!notice || !agent?.session) return false;
  try {agent.session.append('deepbridge/recovery',notice);return true;}
  catch {return false;} // A presentation failure cannot interrupt model/tool ownership.
}
const resumedThrough=new WeakMap();
export function publishProgress(agent){
  if(agent?.session&&Number.isSafeInteger(agent.session.seq))
    resumedThrough.set(agent.session,agent.session.seq-1);
}
export function recoveryResolved(session,seq){return (resumedThrough.get(session)??-1)>=seq;}
