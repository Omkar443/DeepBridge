import test from 'node:test';
import assert from 'node:assert/strict';
import {searchProvider} from '../harness/website-search/client.mjs';

test('search identity follows owning session/project; ownerless searches remain stateless', async()=>{
  let owner={session:{id:'session-a',header:{cwd:'/project-a'}}};
  const sent=[];
  const provider=searchProvider({gateway:'http://127.0.0.1:8002',requestTimeoutMs:10000},()=>owner,
    Error, async(_url,init)=>{sent.push(init);return Response.json({provider:'deepbridge-website',
      content:'Observed answer',sources:[{url:'https://example.org/source',title:'Source'}]});});
  const query={query:'new query',maxResults:3};
  await provider.search(query);await provider.search({...query,query:'second query'});
  const first=sent[0].headers['x-deepbridge-session'];
  assert.equal(first,sent[1].headers['x-deepbridge-session']);
  assert.deepEqual(JSON.parse(sent[1].body),{query:'second query',max_results:3});
  owner={session:{id:'session-b',header:{cwd:'/project-a'}}};await provider.search(query);
  assert.notEqual(first,sent.at(-1).headers['x-deepbridge-session']);
  owner={session:{id:'session-a',header:{cwd:'/project-b'}}};await provider.search(query);
  assert.notEqual(first,sent.at(-1).headers['x-deepbridge-session']);
  owner=undefined;await provider.search(query);
  assert.equal(sent.at(-1).headers['x-deepbridge-session'],undefined);
});

test('uncertain search transport is never resent',async()=>{
  let sends=0;
  const provider=searchProvider({gateway:'http://127.0.0.1:8002'},()=>undefined,Error,
    async()=>{sends++;throw new Error('connection lost');});
  await assert.rejects(()=>provider.search({query:'query'}));
  assert.equal(sends,1);
});
