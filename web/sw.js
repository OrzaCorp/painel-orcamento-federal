// Serviço do aplicativo instalado: busca sempre a versão mais nova na rede
// e usa a cópia guardada só quando o computador estiver sem internet.
const CACHE = 'painel-orc-v1';
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  const r = e.request;
  if (r.method !== 'GET' || new URL(r.url).origin !== location.origin) return;
  e.respondWith(fetch(r).then(res => {
    if (res.ok && (r.mode === 'navigate' || /meta\.json$/.test(r.url))) {
      const c = res.clone();
      caches.open(CACHE).then(k => k.put(r, c));
    }
    return res;
  }).catch(() => caches.match(r)));
});
