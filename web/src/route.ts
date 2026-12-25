/** Where in the app we are. The address keeps it after the #, so that the back button of the phone works. */
import { useEffect, useState, type MouseEvent } from 'react'

const read = () => location.hash.replace(/^#\/?/, '').split('/').filter(Boolean).map(decodeURIComponent)

export function useRoute() {
  const [route, setRoute] = useState(read)
  useEffect(() => {
    const update = () => {
      setRoute(read())
      scrollTo(0, 0)
    }
    addEventListener('hashchange', update)
    return () => removeEventListener('hashchange', update)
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
