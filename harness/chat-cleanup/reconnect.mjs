// Restore the native read channels after a confirmed host restart. Never send work.
export async function restoreCleanupConnection(ctx,ids,active=()=>true,options={}) {
  const now=options.now??Date.now,sleep=options.sleep??(ms=>new Promise(resolve=>setTimeout(resolve,ms)));
  if(!active())return false;
  const timeout=options.timeoutMs??15000,deadline=now()+timeout;
  const current=ctx.sessions.list.getSnapshot().current;
  if(ids.includes(current))ctx.sessions.clear();
  // In-process deletion keeps the transport alive. Legacy restart receipts may recover it.
  if(options.reconnect!==false)ctx.connection.reconnect();
  let timer;
  try{await Promise.race([ctx.sessions.refresh(),new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('Native refresh timed out')),timeout);})]);}
  catch{return false;}finally{clearTimeout(timer);}
  while(active()&&now()<deadline){
    if(ctx.connection.state.getSnapshot()==='connected')return true;
    await sleep(200);
  }
  return active()&&ctx.connection.state.getSnapshot()==='connected';
}
