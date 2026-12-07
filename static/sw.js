// Service worker : l'app s'ouvre même hors ligne (dernières données connues, en lecture).
// Stratégie « réseau d'abord » : en ligne, on a toujours la version à jour.
const CACHE = "dashboard-v1";
const COQUILLE = ["/", "/manifest.webmanifest", "/static/icone-192.png", "/static/favicon-32.png"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(COQUILLE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", e => {
  e.waitUntil(caches.keys()
    .then(cles => Promise.all(cles.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  // L'image Kindle et l'aperçu des règles ne servent à rien hors ligne.
  if (/^\/(kindle\.png|preview|api\/display|api\/rrule)/.test(url.pathname)) return;
  const cle = url.pathname === "/" || url.pathname === "/index.html" ? "/" : e.request;
  e.respondWith(
    fetch(e.request).then(rep => {
      if (rep.ok) { const copie = rep.clone(); caches.open(CACHE).then(c => c.put(cle, copie)); }
      return rep;
    }).catch(() => caches.match(cle).then(r => {
      if (!r) return Response.error();
      const h = new Headers(r.headers); h.set("X-Depuis-Cache", "1");  // la page affiche « Hors ligne »
      return new Response(r.body, { status: r.status, headers: h });
    }))
  );
});
