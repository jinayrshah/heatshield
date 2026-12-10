/* HeatShield service worker (B2): offline shell, last forecast, Web Push.
 *
 * Rules:
 * - Pages and built assets: network first, cached copy when offline.
 * - Forecast data (/api/forecast, /api/city, /api/meta, /api/wards.geojson):
 *   network first. Only the LAST response of each kind is kept (the query is
 *   ignored), so the offline copy is the last place looked at. A cached copy is
 *   returned with an "X-HeatShield-Offline" header holding the time it was
 *   saved, so the page can say clearly that it is old.
 * - Nothing else under /api is cached (accounts, alerts, search).
 */
const SHELL = 'hs-shell-v1'
const DATA = 'hs-data-v1'
const DATA_PATHS = ['/api/forecast', '/api/city', '/api/meta', '/api/wards.geojson']

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(SHELL).then((c) => c.addAll(['/', '/manifest.webmanifest', '/favicon.svg'])))
  self.skipWaiting()
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== SHELL && k !== DATA).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  )
})

async function dataRequest(request, path) {
  const cache = await caches.open(DATA)
  try {
    const resp = await fetch(request)
    if (resp.ok) {
      const body = await resp.clone().blob()
      const headers = new Headers(resp.headers)
      headers.set('X-HeatShield-Saved-At', new Date().toISOString())
      await cache.put(path, new Response(body, { status: 200, headers }))
    }
    return resp
  } catch (err) {
    const saved = await cache.match(path)
    if (!saved) throw err
    const headers = new Headers(saved.headers)
    headers.set('X-HeatShield-Offline', saved.headers.get('X-HeatShield-Saved-At') || '')
    return new Response(await saved.blob(), { status: 200, headers })
  }
}

async function shellRequest(request) {
  const cache = await caches.open(SHELL)
  try {
    const resp = await fetch(request)
    if (resp.ok && resp.type === 'basic') await cache.put(request.mode === 'navigate' ? '/' : request, resp.clone())
    return resp
  } catch (err) {
    const saved = await cache.match(request.mode === 'navigate' ? '/' : request)
    if (saved) return saved
    throw err
  }
}

self.addEventListener('fetch', (event) => {
  const req = event.request
  if (req.method !== 'GET') return
  const url = new URL(req.url)
  if (url.origin !== self.location.origin) return // map tiles: browser cache only
  if (url.pathname.startsWith('/api/')) {
    if (DATA_PATHS.includes(url.pathname)) event.respondWith(dataRequest(req, url.pathname))
    return
  }
  event.respondWith(shellRequest(req))
})

self.addEventListener('push', (event) => {
  let msg = { title: 'HeatShield', body: '', url: '/#/alerts' }
  try { msg = { ...msg, ...event.data.json() } } catch (e) { /* keep defaults */ }
  event.waitUntil(self.registration.showNotification(msg.title, {
    body: msg.body,
    icon: '/icon-192.png',
    badge: '/icon-192.png',
    data: { url: msg.url },
    tag: 'heatshield-alert',
    renotify: true,
  }))
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const target = (event.notification.data && event.notification.data.url) || '/#/alerts'
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((wins) => {
      for (const w of wins) if ('focus' in w) { w.navigate(target); return w.focus() }
      return self.clients.openWindow(target)
    }),
  )
})
