import test from 'node:test';
import assert from 'node:assert/strict';
import {createHandler,searchURL,COURTS,TYPES} from './search.mjs';
import * as browser from '../../../public/play/open-case-law/discovery.mjs';
const atom='<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"></feed>';
const request=(qs='',init={})=>new Request('https://evolvetech-dev.netlify.app/api/case-law/search?'+qs,init);
test('a search is fixed to the public opinion feed; court/name/citation modes preserve scope',()=>{
  const name=searchURL({q:'Miranda v. Arizona',mode:'name',court:'scotus'});
  assert.equal(new URL(name.url).hostname,'www.courtlistener.com');assert.equal(new URL(name.url).pathname,'/feed/search/');
  assert.equal(new URL(name.url).searchParams.get('type'),'o');assert.match(name.query,/caseName:\("Miranda v\. Arizona"\)/);assert.match(name.query,/ court_id:\(scotus\)$/);
  assert.match(searchURL({q:'384 U.S. 436',mode:'citation'}).query,/citation:/);
  assert.throws(()=>searchURL({q:'a',court:'https://evil.example'}));assert.throws(()=>searchURL({q:'x'.repeat(501)}));
});
test('normal search returns the actual upstream feed and exact query provenance',async()=>{
  let called;const handler=createHandler({fetcher:async u=>{called=u;return new Response(atom);}});
  const response=await handler(request('q=vehicle+warrant',{headers:{Origin:'https://www.evolvetech.dev'}}));
  assert.equal(response.status,200);assert.equal(response.headers.get('access-control-allow-origin'),'https://www.evolvetech.dev');
  const data=await response.json();assert.equal(data.xml,atom);assert.equal(data.query,'vehicle warrant');assert.match(called,/courtlistener\.com\/feed\/search/);assert.equal(data.order,'newest');assert.ok(data.retrieved_at);
});
test('validation and CORS reject requests before contacting upstream',async()=>{
  let calls=0;const handler=createHandler({fetcher:async()=>{calls++;return new Response(atom);}});
  assert.equal((await handler(request('q=x',{headers:{Origin:'https://evil.example'}}))).status,403);
  assert.equal((await handler(request('q=x',{method:'POST'}))).status,405);
  assert.equal((await handler(request('q='))).status,400);
  assert.equal((await handler(request('q=x',{method:'OPTIONS',headers:{Origin:'https://www.evolvetech.dev'}}))).status,204);
  assert.equal(calls,0);
});
test('provider blocking, HTML, oversized responses, and timeouts are actionable errors, never empty searches',async()=>{
  for(const response of [new Response('',{status:202}),new Response('blocked',{status:403}),new Response('<html>blocked</html>'),new Response('x'.repeat(2000001))]){
    const r=await createHandler({fetcher:async()=>response})(request('q=test'));assert.equal(r.status,502);const data=await r.json();assert.match(data.error,/unavailable/);assert.match(data.source_url,/courtlistener\.com/);
  }
  const r=await createHandler({timeoutMs:5,fetcher:async(_,options)=>new Promise((_,reject)=>options.signal.addEventListener('abort',()=>reject(Error('aborted'))))})(request('q=test'));
  assert.equal(r.status,502);assert.match((await r.json()).error,/timed out/);
});
test('court filters use court_id, which CourtListener filters on (court: matches court names, so scotus found nothing)',()=>{
  for(const court of Object.keys(COURTS).filter(c=>c!=='all')){
    const {query}=searchURL({q:'money transmitting',court});
    assert.match(query,/^\(money transmitting\) AND court_id:\([a-z0-9]+( OR [a-z0-9]+)*\)$/);assert.doesNotMatch(query,/ court:/);
  }
  assert.equal(searchURL({q:'x'}).query,'x');
  const trial=searchURL({q:'x',court:'federal-trial'}).query.match(/\((.*)\)$/)[1].split(' OR ');
  assert.equal(trial.length,94);assert.equal(new Set(trial).size,94);
  for(const id of ['nysd','dcd','cand','txnd','prd','vid'])assert.ok(trial.includes(id),id);
  for(const id of ['scotus','ca9','cal'])assert.ok(!trial.includes(id),id);
});
test('court filings search the RECAP Archive; citation mode stays opinions-only',async()=>{
  const filings=searchURL({q:'Tornado Cash',type:'filings',court:'federal-trial'});
  assert.equal(new URL(filings.url).searchParams.get('type'),'r');assert.equal(new URL(filings.original).searchParams.get('type'),'r');assert.equal(filings.type,'filings');
  assert.equal(new URL(searchURL({q:'x'}).url).searchParams.get('type'),'o');
  assert.throws(()=>searchURL({q:'384 U.S. 436',mode:'citation',type:'filings'}),/keywords or case name/);
  assert.throws(()=>searchURL({q:'x',type:'dockets'}));
  let called;const handler=createHandler({fetcher:async u=>{called=u;return new Response(atom);}});
  const data=await (await handler(request('q=Tornado+Cash&type=filings'))).json();
  assert.equal(new URL(called).searchParams.get('type'),'r');assert.equal(data.type,'filings');assert.match(data.provider,/RECAP/);
});
test('the workspace builds the same CourtListener search as the relay',()=>{
  assert.deepEqual({...browser.COURTS},{...COURTS});assert.deepEqual({...browser.TYPES},{...TYPES});
  for(const params of [{q:'due process',court:'scotus'},{q:'Brown v. Board',mode:'name',court:'federal-trial',type:'filings'},{q:'384 U.S. 436',mode:'citation'}])
    assert.equal(browser.courtListenerLink(params),searchURL(params).original);
});
test('feed links: opinions always, RECAP filings only when searching filings, nothing off CourtListener',()=>{
  assert.deepEqual(browser.feedLink('https://www.courtlistener.com/opinion/4770652/united-states-v-harmon/'),{id:'courtlistener:4770652',kind:'opinion'});
  const doc='https://www.courtlistener.com/docket/67720764/290/united-states-v-storm/';
  assert.equal(browser.feedLink(doc),null);
  assert.deepEqual(browser.feedLink(doc,true),{id:'courtlistener-recap:67720764-290',kind:'filing'});
  assert.deepEqual(browser.feedLink('https://www.courtlistener.com/docket/68023155/60/1/sec-v-payward/',true),{id:'courtlistener-recap:68023155-60-1',kind:'filing'});
  assert.equal(browser.feedLink('https://www.courtlistener.com/docket/67720764/united-states-v-storm/',true),null);
  assert.equal(browser.feedLink('https://evil.example/opinion/1/x/',true),null);assert.equal(browser.feedLink('',true),null);
});
