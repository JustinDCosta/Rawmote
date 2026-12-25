import { useEffect, useState } from 'react'
import { session } from './api'
import type { Snapshot } from './types'

const SIGNED_OUT = 4401

/**
 * The current state of everything, kept up to date while the app is in the foreground.
 * It disconnects in the background, which is also how the server knows that a notification is needed.
 */
export function useLive(): { state: Snapshot | null; connected: boolean } {
  const [state, setState] = useState<Snapshot | null>(null)
  const [connected, setConnected] = useState(true)

  useEffect(() => {
    let socket: WebSocket | null = null
    let retry = 0
    let wait = 500
    let version = ''

    const connect = () => {
      clearTimeout(retry)
      if (socket || document.visibilityState === 'hidden') return
      const mine = new WebSocket(`${location.origin.replace(/^http/, 'ws')}/api/live`)
      socket = mine
      mine.onopen = () => mine.send(session.token)
      mine.onmessage = (event) => {
        wait = 500
        setConnected(true)
        const next: Snapshot = JSON.parse(event.data)
        // The server was updated in the meantime, and this app with it.
        if (version && next.version !== version) return location.reload()
        version = next.version
        setState(next)
      }
      mine.onclose = (event) => {
        if (socket !== mine) return
        socket = null
        if (event.code === SIGNED_OUT) return session.close()
        setConnected(false)
        retry = window.setTimeout(connect, wait)
        wait = Math.min(wait * 2, 8000)
      }
    }
    const disconnect = () => {
      const old = socket
      socket = null
      old?.close()
    }
    const onVisibility = () => {
      if (document.visibilityState === 'hidden') return disconnect()
      wait = 500
      connect()
    }

    connect()
    document.addEventListener('visibilitychange', onVisibility)
    window.addEventListener('online', connect)
    return () => {
      document.removeEventListener('visibilitychange', onVisibility)
      window.removeEventListener('online', connect)
      clearTimeout(retry)
      disconnect()
    }
  }, [])

  return { state, connected }
}
