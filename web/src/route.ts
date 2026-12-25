/** Where in the app we are. The address keeps it after the #, so that the back button of the phone works. */
import { useEffect, useState, type MouseEvent } from 'react'
import { flushSync } from 'react-dom'

const read = () => location.hash.replace(/^#\/?/, '').split('/').filter(Boolean).map(decodeURIComponent)

export function useRoute() {
  const [route, setRoute] = useState(read)
  useEffect(() => {
    let depth = read().length
    // Some browsers already slide the page along with the finger.
    let slid = false
    const moved = (event: PopStateEvent) => (slid = event.hasUAVisualTransition)
    const update = () => {
      const next = read()
      const show = () => {
        flushSync(() => setRoute(next))
        scrollTo(0, 0)
      }
      document.documentElement.dataset.way = next.length < depth ? 'back' : 'forward'
      const still = slid || next.length === depth || matchMedia('(prefers-reduced-motion: reduce)').matches
      depth = next.length
      slid = false
      if (still || !document.startViewTransition) show()
      else document.startViewTransition(show)
    }
    addEventListener('popstate', moved)
    addEventListener('hashchange', update)
    return () => {
      removeEventListener('popstate', moved)
      removeEventListener('hashchange', update)
    }
  }, [])
  return route
}

/** For a link to the page above: goes back if that is where we came from, instead of piling up history. */
export function goBack(event: MouseEvent<HTMLAnchorElement>) {
  const { navigation } = window as { navigation?: { currentEntry: { index: number }; entries: () => { url: string }[] } }
  const previous = navigation?.entries()[navigation.currentEntry.index - 1]
  if (previous?.url !== event.currentTarget.href) return
  event.preventDefault()
  history.back()
}
