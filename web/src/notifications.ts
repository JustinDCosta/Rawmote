import { call, post, Problem } from './api'

const canNotify = () => 'serviceWorker' in navigator && 'PushManager' in window

/** "unavailable", "blocked" by the person, "on" or "off". */
export async function notificationState(): Promise<'unavailable' | 'blocked' | 'on' | 'off'> {
  if (!canNotify()) return 'unavailable'
  if (Notification.permission === 'denied') return 'blocked'
  const worker = await navigator.serviceWorker.getRegistration()
  return (await worker?.pushManager.getSubscription()) ? 'on' : 'off'
}

export async function turnOnNotifications() {
  if ((await Notification.requestPermission()) !== 'granted')
    throw new Problem('Notifications are blocked for Rawmote. You can allow them in the settings of your browser.')
  const worker = await navigator.serviceWorker.ready
  const { key } = await call<{ key: string }>('GET', '/api/notifications')
  // A subscription made for another server key would never deliver anything.
  await (await worker.pushManager.getSubscription())?.unsubscribe()
  const subscription = await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key })
  const { endpoint, keys } = subscription.toJSON()
  await post('/api/notifications', { endpoint, keys })
}

export async function turnOffNotifications() {
  const worker = await navigator.serviceWorker.getRegistration()
  const subscription = await worker?.pushManager.getSubscription()
  if (!subscription) return
  await post('/api/notifications/off', { endpoint: subscription.endpoint })
  await subscription.unsubscribe()
}
