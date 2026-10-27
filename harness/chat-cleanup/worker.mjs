// The native process owns lifecycle and cache mutations; Python owns leased files/SQL.
import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';

export function runCleanupWorker(config,id,onPhase) {
  return new Promise((resolve,reject)=>{
    const child=spawn('python3',[config.worker],{stdio:['pipe','pipe','pipe']});
    let result,failure,chain=Promise.resolve();
    const timer=setTimeout(()=>{failure=Error('Cleanup worker timed out. Inspect its receipt before retrying.');child.kill('SIGTERM');},120000);
    timer.unref();
    const input=createInterface({input:child.stdout});
    child.stderr.resume(); // Never include private worker diagnostics in a browser response.
    input.on('line',line=>{chain=chain.then(async()=>{
      try {
        if(line.length>262144)throw Error('Cleanup worker response exceeded its limit.');
        const message=JSON.parse(line);
        if(message.result){result=message.result;return;}
        const value=await onPhase(message.phase,message.token);
        child.stdin.write(JSON.stringify({ok:true,value})+'\n');
      }catch(error){failure=error;child.stdin.write(JSON.stringify({ok:false})+'\n');}
    });});
    child.on('error',error=>{clearTimeout(timer);reject(error);});
    child.on('close',()=>{clearTimeout(timer);chain.then(()=>{
      if(result)resolve(result);
      else reject(failure??Error('Cleanup worker stopped. Inspect the saved receipt; no deletion was replayed.'));
    },reject);});
    child.stdin.on('error',()=>{});
    child.stdin.write(JSON.stringify({directory:config.stateRoot,session_root:config.sessionRoot,
      archive_root:config.archiveRoot,request_name:'live-'+id+'.json'})+'\n');
  });
}
