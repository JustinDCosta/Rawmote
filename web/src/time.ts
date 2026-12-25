import { useEffect, useState } from 'react'

const DAY = 86400

/** Seconds since 1970, refreshed often enough for whatever is being shown. */
export function useNow(everySeconds: number): number {
  const [now, setNow] = useState(() => Date.now() / 1000)
  useEffect(() => {
    setNow(Date.now() / 1000)
    const timer = setInterval(() => setNow(Date.now() / 1000), everySeconds * 1000)
    return () => clearInterval(timer)
  }, [everySeconds])
  return now
}

const startOfDay = (seconds: number) => new Date(seconds * 1000).setHours(0, 0, 0, 0) / 1000

const daysAgo = (then: number, now: number) => Math.round((startOfDay(now) - startOfDay(then)) / DAY)

export const clock = (seconds: number) =>
  new Date(seconds * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })

/** "Friday 25 December", as on a lock screen. */
export const longDay = (seconds: number) =>
  new Date(seconds * 1000).toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })

/** "Today", "Yesterday", "Monday" or "12 December". */
export function day(then: number, now: number): string {
  const days = daysAgo(then, now)
  if (days <= 0) return 'Today'
  if (days === 1) return 'Yesterday'
  const date = new Date(then * 1000)
  return days < 7
    ? date.toLocaleDateString('en-GB', { weekday: 'long' })
    : date.toLocaleDateString('en-GB', { day: 'numeric', month: 'long' })
}

/** "14:05", "yesterday 14:05", "Monday 14:05" or "12 December". */
export function moment(then: number, now: number): string {
  const days = daysAgo(then, now)
  if (days <= 0) return clock(then)
  if (days === 1) return `yesterday ${clock(then)}`
  return days < 7 ? `${day(then, now)} ${clock(then)}` : day(then, now)
}

/** "1:42" until a moment, never below zero. */
export function countdown(until: number, now: number): string {
  const left = Math.max(0, Math.ceil(until - now))
  return `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`
}
