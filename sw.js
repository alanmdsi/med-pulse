const C="med-pulse-v5",A=["./","./index.html","./data/guidelines.json","./manifest.json","./icon.svg"];
self.addEventListener("install",e=>{e.waitUntil(caches.open(C).then(c=>c.addAll(A)).then(()=>self.skipWaiting()))});
self.addEventListener("activate",e=>{e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x!=C).map(x=>caches.delete(x)))).then(()=>self.clients.claim()))});
self.addEventListener("fetch",e=>{const r=e.request;if(r.method!="GET")return;if(new URL(r.url).origin!=location.origin)return;e.respondWith(caches.match(r).then(c=>c||fetch(r).then(n=>{if(n.ok){let k=n.clone();caches.open(C).then(x=>x.put(r,k))}return n}).catch(()=>r.mode=="navigate"?caches.match("./index.html"):null)))});
