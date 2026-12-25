/** Shows notifications, and opens the app even while the server is out of reach. */
const SHELL = 'rawmote-shell'

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(SHELL).then((cache) => cache.add('/')))
  self.skipWaiting()
})

self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))

self.addEventListener('fetch', (event) => {
  const { request } = event
  const url = new URL(request.url)
  if (request.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith('/api/') || url.pathname.startsWith('/install/')) return
  if (request.mode === 'navigate') event.respondWith(freshPage(request))
  else if (url.pathname.startsWith('/assets/')) event.respondWith(keptFile(request))
})

/** The page comes from the server, or from the last visit if the server takes too long. */
async function freshPage(request) {
  const cache = await caches.open(SHELL)
  try {
    const page = await fetch(request, { signal: AbortSignal.timeout(3000) })
    if (page.ok) await cache.put('/', page.clone())
    return page
  } catch {
    return (await cache.match('/')) ?? Response.error()
  }
}

/** Files in /assets never change: a new version gets a new name. */
async function keptFile(request) {
  const cache = await caches.open(SHELL)
  const kept = await cache.match(request)
  if (kept) return kept
  const file = await fetch(request)
  if (file.ok) {
    await cache.put(request, file.clone())
    await forgetOldFiles(cache)
  }
  return file
}

async function forgetOldFiles(cache) {
  const page = await (await cache.match('/'))?.text()
  if (!page) return
  const styles = [...page.matchAll(/\/assets\/[^"]+\.css/g)].map(([path]) => path)
  const lists = await Promise.all(styles.map(async (path) => (await cache.match(path))?.text() ?? ''))
  const wanted = page + lists.join('')
  for (const { url } of await cache.keys()) {
    const { pathname } = new URL(url)
    if (pathname.startsWith('/assets/') && !wanted.includes(pathname.split('/').pop())) await cache.delete(url)
  }
}

self.addEventListener('push', (event) => {
  const { title, body, tag, quiet, canKeep, ...data } = event.data.json()
  event.waitUntil(
    self.registration.showNotification(title, {
      body,
      tag,
      data,
      silent: quiet,
      renotify: !quiet,
      icon: '/icon-192.png',
      badge: '/badge.png',
      actions: canKeep ? [{ action: 'keep', title: 'Keep it on' }] : [],
    }),
  )
})

self.addEventListener('notificationclick', (event) => {
  const { action, notification } = event
  notification.close()
  const { watchId, unlock } = notification.data ?? {}
  const page = action === 'keep' ? `/#/do/keep/${watchId}` : unlock ? `/#/do/unlock/${unlock}` : '/#/'
  event.waitUntil(open(page))
})

async function open(page) {
  const [app] = await self.clients.matchAll({ type: 'window' })
  if (!app) return self.clients.openWindow(page)
  await app.focus()
  return app.navigate(page)
}
