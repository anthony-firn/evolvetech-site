import {safeURL,normalize} from './engine.mjs';
// CourtListener court IDs (court_id field); netlify/lib/open-case-law/search.mjs relays with the same table.
const APPEALS='scotus OR ca1 OR ca2 OR ca3 OR ca4 OR ca5 OR ca6 OR ca7 OR ca8 OR ca9 OR ca10 OR ca11 OR cadc OR cafc';
const DISTRICTS='almd alnd alsd akd azd ared arwd cacd caed cand casd cod ctd ded dcd flmd flnd flsd gamd gand gasd hid idd ilcd ilnd ilsd innd insd iand iasd ksd kyed kywd laed lamd lawd med mdd mad mied miwd mnd msnd mssd moed mowd mtd ned nvd nhd njd nmd nyed nynd nysd nywd nced ncmd ncwd ndd ohnd ohsd oked oknd okwd ord paed pamd pawd rid scd sdd tned tnmd tnwd txed txnd txsd txwd utd vtd vaed vawd waed wawd wvnd wvsd wied wiwd wyd gud nmid prd vid'.split(' ').join(' OR ');
export const COURTS=Object.freeze({all:'',california:'cal OR calctapp',scotus:'scotus',federal:APPEALS,'federal-trial':DISTRICTS});
export const TYPES=Object.freeze({opinions:'o',filings:'r'});
/** The same search on CourtListener itself, sorted by relevance. */
export function courtListenerLink({q,mode='keywords',court='all',type='opinions'}){
  if(mode!=='keywords')q=(mode==='name'?'caseName':'citation')+':("'+q.replaceAll('"','').replaceAll('\\',' ')+'")';
  if(COURTS[court])q='('+q+') AND court_id:('+COURTS[court]+')';
  return 'https://www.courtlistener.com/?'+new URLSearchParams({q,type:TYPES[type]||'o',order_by:'score desc'});
}
export const API=['localhost','127.0.0.1'].includes(globalThis.location?.hostname)?'/api/case-law/search':'https://evolvetech-dev.netlify.app/api/case-law/search';
function plain(value){
  let s=value;
  for(let i=0;i<2;i++)s=s.replace(/&#(x[\da-f]+|\d+);|&(amp|lt|gt|quot|apos|nbsp);/gi,(match,num,name)=>{
    if(num){const n=num[0].toLowerCase()==='x'?parseInt(num.slice(1),16):Number(num);return n>0&&n<=0x10ffff?String.fromCodePoint(n):'';}
    return {amp:'&',lt:'<',gt:'>',quot:'"',apos:"'",nbsp:' '}[name.toLowerCase()];
  });
  return s.replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,'').replace(/<style\b[^>]*>[\s\S]*?<\/style>/gi,'').replace(/<[^>]*>/g,' ').replace(/\s+/g,' ').replace(/Original document\s*$/,'').trim();
}
/** Which feed links become records: CourtListener opinions, and RECAP filings when searching filings. */
export function feedLink(url,filings=false){
  if(!url||new URL(url).hostname!=='www.courtlistener.com')return null;
  const path=new URL(url).pathname;const opinion=/^\/opinion\/(\d+)\//.exec(path);
  if(opinion)return {id:'courtlistener:'+opinion[1],kind:'opinion'};
  // A filing is /docket/ID/DOCUMENT/ or /docket/ID/DOCUMENT/ATTACHMENT/, followed by the case slug.
  const filing=filings&&/^\/docket\/(\d+)\/(\d+)\/(?:(\d+)\/)?/.exec(path);
  return filing?{id:'courtlistener-recap:'+filing.slice(1).filter(Boolean).join('-'),kind:'filing'}:null;
}
export async function parseFeed(data){
  if(typeof data.xml!=='string'||data.xml.length>2000000)throw Error('The search service returned an invalid response.');
  const dom=new DOMParser().parseFromString(data.xml,'application/xml');
  if(dom.querySelector('parsererror')||dom.documentElement.localName!=='feed')throw Error('The search service returned an unreadable feed.');
  const ns='http://www.w3.org/2005/Atom';const records=[];const seen=new Set();const filings=data.type==='filings';
  for(const entry of [...dom.getElementsByTagNameNS(ns,'entry')].slice(0,50)){
    const value=name=>entry.getElementsByTagNameNS(ns,name)[0]?.textContent?.trim()||'';
    const url=safeURL([...entry.getElementsByTagNameNS(ns,'link')].find(n=>n.getAttribute('rel')==='alternate')?.getAttribute('href'));
    const link=feedLink(url,filings);if(!link||seen.has(url))continue;
    seen.add(url);const title=value('title');if(!title)continue;
    const {id}=link;const opinion=link.kind==='opinion';
    records.push({id,title,url,court:value('name'),date:value('published').slice(0,10),text:plain(value('summary'))||(opinion?'No preview supplied. Open the original opinion to read this case.':'No preview supplied. Open the filing on CourtListener to read it.'),content_type:'snippet',publication:'unknown',kind:opinion?'opinion':'filing',retrieved_at:data.retrieved_at,metadata:{discovered_via:opinion?'CourtListener public Atom search feed':'CourtListener RECAP Archive public feed',search_query:data.query,authority:{stage:'unverified'}}});
  }
  return normalize(records);
}
export async function discover(params,{signal,fetcher=fetch}={}){
  const response=await fetcher(API+'?'+new URLSearchParams(params),{signal,credentials:'omit'});
  let data;try{data=await response.json();}catch{throw Error('The search service is unavailable. Please try again.');}
  if(!response.ok)throw Error(data.error||'Case search is temporarily unavailable.');
  return {...data,records:await parseFeed(data)};
}
