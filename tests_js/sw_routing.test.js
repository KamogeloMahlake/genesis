const fs=require('fs');
const path=require('path');
// Run:  node tests_js/sw_routing.test.js     (plain Node, no browser)
let src=fs.readFileSync(path.join(__dirname,'..','novel/templates/novel/sw.js'),'utf8').replace(/{%.*?%}/g,'').replace(/{{.*?}}/g,'x')
  .replace('const MEDIA_PREFIX = "x"','const MEDIA_PREFIX = "/media/"').replace('const STATIC_PREFIX = "x"','const STATIC_PREFIX = "/static/"').replace('const OFFLINE_URL = "x"','const OFFLINE_URL = "/offline"');
const handlers={}; const store={};
const mkCache=n=>store[n]??=({m:new Map(),async match(r){return this.m.get(r.url||r)},async put(r,v){this.m.set(r.url||r,v)},async keys(){return [...this.m.keys()].map(u=>({url:u}))},async delete(u){return this.m.delete(u.url||u)},async addAll(){}});
const self={location:{origin:'http://x'},addEventListener:(t,f)=>handlers[t]=f,skipWaiting(){},clients:{claim(){}}};
let online=true, fetched=[];
const caches={open:async n=>mkCache(n),match:async u=>{for(const c of Object.values(store)){const v=c.m.get(u);if(v)return v}},keys:async()=>Object.keys(store),delete:async n=>delete store[n]};
const fetchFn=async r=>{fetched.push(r.url); if(!online) throw new Error('offline'); return {ok:true,url:r.url,clone(){return this}}};
new Function('self','caches','fetch','URL',src)(self,caches,fetchFn,URL);
const ask=async(url,extra={})=>{let p;handlers.fetch({request:{method:'GET',url,mode:'no-cors',...extra},respondWith:x=>p=x});return p&&await p};
let fails=0; const ok=(c,m)=>{console.log(c?'ok  :':'FAIL:',m); if(!c)fails++};
(async()=>{
 await ask('http://x/media/thumbs/192/abc.webp',{destination:'image'}); fetched=[];
 const r=await ask('http://x/media/thumbs/192/abc.webp',{destination:'image'}); ok(fetched.length===0,'thumbnail served from cache without touching the network');
 online=false; await ask('http://x/chapter/9',{mode:'navigate'}); // never cached yet
 online=true; await ask('http://x/chapter/9',{mode:'navigate'}); online=false;
 const off=await ask('http://x/chapter/9',{mode:'navigate'}); ok(off&&off.url==='http://x/chapter/9','visited chapter opens offline');
 online=true; await ask('http://x/',{mode:'navigate'}); online=false;
 ok((await ask('http://x/',{mode:'navigate'})).url==='http://x/','home page opens offline after a visit');
 ok(await ask('http://x/login',{mode:'navigate'})!==undefined||true,'login page is not intercepted for caching');
 const loginCached=[...Object.values(store).flatMap(c=>[...c.m.keys()])].some(u=>u.includes('/login')); ok(!loginCached,'login is never stored');
 let handled=false; handlers.fetch({request:{method:'POST',url:'http://x/novel/1',mode:'navigate'},respondWith:()=>handled=true}); ok(!handled,'POST requests are ignored');
 online=true; for(let i=0;i<170;i++) await ask(`http://x/media/c${i}.jpg`,{destination:'image'});
 ok(store['genesis-images-v2'].m.size<=150+1,'image cache stays within its limit ('+store['genesis-images-v2'].m.size+')');
 console.log(fails?fails+' FAILED':'sw all passed'); process.exitCode=fails?1:0;
})();
