/* Genesis service worker: keeps the most-used resources close to the reader.
 *  - /static files and the Bootstrap / Font Awesome CDN files: stale-while-revalidate
 *  - cover thumbnails (/media/thumbs/, named by content hash so they never change): cache first
 *  - other cover images: stale-while-revalidate
 *  - home, Novels lists, novel pages and chapters: network first, saved copy when offline
 *  - any other page: network, with a friendly offline page if there is no connection
 *  - POSTs, admin, login and API-style requests are never touched
 * Each cache has a size limit so the worker cannot fill a phone.
 */
const VERSION = "v2";
const STATIC_CACHE = "genesis-static-" + VERSION;
const PAGE_CACHE = "genesis-pages-" + VERSION;
const IMAGE_CACHE = "genesis-images-" + VERSION;
const MAX_PAGES = 60;
const MAX_IMAGES = 150;
const MEDIA_PREFIX = "{{ media_prefix|escapejs }}";
const THUMB_PREFIX = MEDIA_PREFIX + "thumbs/";
// Pages worth keeping for offline reading: home, browse lists, a novel, a chapter.
const SAVED_PAGES = [/^\/$/, /^\/novels\//, /^\/novel\/\d+$/, /^\/chapter\/\d+$/];
const STATIC_PREFIX = "{{ static_prefix|escapejs }}";
const OFFLINE_URL = "{{ offline_url|escapejs }}";
const PRECACHE = [{% for url in precache %}"{{ url|escapejs }}"{% if not forloop.last %}, {% endif %}{% endfor %}];
const CDN_HOSTS = ["cdn.jsdelivr.net", "use.fontawesome.com"];

self.addEventListener("install", event => {
  event.waitUntil(
    caches.open(STATIC_CACHE).then(cache => cache.addAll(PRECACHE)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => ![STATIC_CACHE, PAGE_CACHE, IMAGE_CACHE].includes(k)).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

// The page asks for this on log out so the next person on the device can't open saved chapters.
self.addEventListener("message", event => {
  if (event.data === "clear-pages") event.waitUntil(caches.delete(PAGE_CACHE));
});

async function trim(cache, max) {
  const keys = await cache.keys();
  for (let i = 0; i < keys.length - max; i++) await cache.delete(keys[i]);
}

async function staleWhileRevalidate(request) {
  const cache = await caches.open(STATIC_CACHE);
  const cached = await cache.match(request);
  const refresh = fetch(request).then(response => {
    if (response.ok || response.type === "opaque") cache.put(request, response.clone());
    return response;
  }).catch(() => cached);
  return cached || refresh;
}

async function networkFirstPage(request) {
  const cache = await caches.open(PAGE_CACHE);
  try {
    const response = await fetch(request);
    if (response.ok) {
      await cache.put(request, response.clone());
      trim(cache, MAX_PAGES);
    }
    return response;
  } catch (err) {
    return (await cache.match(request)) || (await caches.match(OFFLINE_URL));
  }
}

// Covers: thumbnails are immutable (the name contains a hash), so answer from cache first.
async function cachedImage(request, immutable) {
  const cache = await caches.open(IMAGE_CACHE);
  const cached = await cache.match(request);
  if (cached && immutable) return cached;
  const refresh = fetch(request).then(response => {
    if (response.ok) {
      cache.put(request, response.clone());
      trim(cache, MAX_IMAGES);
    }
    return response;
  }).catch(() => cached);
  return cached || refresh;
}

self.addEventListener("fetch", event => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  const sameOrigin = url.origin === self.location.origin;

  if (sameOrigin && request.mode === "navigate" && SAVED_PAGES.some(re => re.test(url.pathname))) {
    event.respondWith(networkFirstPage(request));
  } else if (sameOrigin && url.pathname.startsWith(THUMB_PREFIX)) {
    event.respondWith(cachedImage(request, true));
  } else if (sameOrigin && url.pathname.startsWith(MEDIA_PREFIX) && request.destination === "image") {
    event.respondWith(cachedImage(request, false));
  } else if (sameOrigin && url.pathname.startsWith(STATIC_PREFIX)) {
    event.respondWith(staleWhileRevalidate(request));
  } else if (!sameOrigin && CDN_HOSTS.includes(url.hostname)) {
    event.respondWith(staleWhileRevalidate(request));
  } else if (sameOrigin && request.mode === "navigate") {
    event.respondWith(fetch(request).catch(() => caches.match(OFFLINE_URL)));
  }
});
