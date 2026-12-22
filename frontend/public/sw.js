// ai: claude-sonnet-5-5 | 2026-12-22
// Minimal service worker. Chrome needs one to offer "Install app", and it gives the app a
// useful screen when the server can't be reached (usually: Tailscale is off on the phone).
//
// It deliberately does NOT cache pages, assets or API responses, so a deploy is picked up on the
// next load and prices are never stale. The only thing stored is the offline page, and it is
// only served when a page navigation fails outright.
const CACHE = 'costco-offline-v1'
const OFFLINE_URL = '/offline.html'

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.add(OFFLINE_URL)))
  self.skipWaiting()
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  // Page navigations only; everything else (assets, /api/*) goes straight to the network.
  if (event.request.mode !== 'navigate') return
  event.respondWith(fetch(event.request).catch(() => caches.match(OFFLINE_URL)))
})
