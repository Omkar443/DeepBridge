// Observe app fetch/XHR without changing their results. Bounded evidence stays local.
(() => {
  const limit=262144,maximum=64;let count=0;
  window.__harnessObservationPending=0;
  window.__harnessObserve=true;
  const encode=bytes=>{let value='';for(let i=0;i<bytes.length;i+=32768)
    value+=String.fromCharCode(...bytes.subarray(i,i+32768));return btoa(value);};
  const requestBody=body=>typeof body==='string'?body:'';
  async function record(response,method,body) {
    if(!window.__harnessObserve || count++>=maximum)return;
    window.__harnessObservationPending++;
    try {
      const reader=response.clone().body?.getReader(),chunks=[];let size=0,truncated=false;
      if(reader)while(true){const part=await reader.read();if(part.done)break;
        const take=part.value.slice(0,Math.max(0,limit+1-size));chunks.push(take);size+=take.length;
        if(size>limit){truncated=true;await reader.cancel();break;}}
      const bytes=new Uint8Array(Math.min(size,limit));let offset=0;
      for(const part of chunks){const take=part.slice(0,bytes.length-offset);bytes.set(take,offset);offset+=take.length;}
      await window.__harnessObservedResponse({url:response.url,method,status:response.status,
        headers:[...response.headers.entries()],body:encode(bytes),truncated,
        request_body:body.slice(0,8192),request_body_truncated:body.length>8192});
    }catch{}finally{window.__harnessObservationPending--;}
  }
  const original=window.fetch;
  window.fetch=async function(input,init){
    const response=await original.apply(this,arguments);
    void record(response,init?.method || input?.method || 'GET',requestBody(init?.body));
    return response;
  };
  const open=XMLHttpRequest.prototype.open,send=XMLHttpRequest.prototype.send;
  const requests=new WeakMap();
  XMLHttpRequest.prototype.open=function(method,url){requests.set(this,{method,url});return open.apply(this,arguments);};
  XMLHttpRequest.prototype.send=function(body){
    const request=requests.get(this)||{};
    this.addEventListener('load',()=>{
      if(!window.__harnessObserve || count++>=maximum)return;
      if(this.responseType && this.responseType!=='text' && this.responseType!=='json')return;
      const text=this.responseType==='json'?JSON.stringify(this.response):this.responseText;
      const bytes=new TextEncoder().encode((text||'').slice(0,limit+1));
      window.__harnessObservationPending++;
      void window.__harnessObservedResponse({url:this.responseURL,method:request.method||'GET',
        status:this.status,headers:this.getAllResponseHeaders().trim().split(/[\r\n]+/)
          .filter(Boolean).map(line=>{const p=line.indexOf(':');return [line.slice(0,p),line.slice(p+1).trim()];}),
        body:encode(bytes.slice(0,limit)),truncated:bytes.length>limit || (text||'').length>limit,
        request_body:requestBody(body).slice(0,8192),request_body_truncated:requestBody(body).length>8192})
        .catch(()=>{}).finally(()=>window.__harnessObservationPending--);
    },{once:true});
    return send.apply(this,arguments);
  };
})();
