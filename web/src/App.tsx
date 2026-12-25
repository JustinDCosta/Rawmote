import { useEffect, useState, useSyncExternalStore } from 'react'
import { session } from './api'
import { useLive } from './live'
import { Activity } from './pages/Activity'
import { BridgeSettings } from './pages/BridgeSettings'
import { AddComputer, ComputerSettings } from './pages/ComputerSettings'
import { AddPlug, PlugSettings } from './pages/PlugSettings'
import { Remote } from './pages/Remote'
import { Settings } from './pages/Settings'
import { Welcome } from './pages/Welcome'
import { Messages } from './ui'

const readRoute = () => location.hash.replace(/^#\/?/, '').split('/').filter(Boolean).map(decodeURIComponent)

function useRoute() {
  const [route, setRoute] = useState(readRoute)
  useEffect(() => {
    const update = () => {
      setRoute(readRoute())
      scrollTo(0, 0)
    }
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  return route
}

export function App() {
  const route = useRoute()
  const token = useSyncExternalStore(session.subscribe, () => session.token)
  return <Messages>{token ? <SignedIn route={route} /> : <Welcome code={route[0] === 'join' ? (route[1] ?? '') : ''} />}</Messages>
}

function SignedIn({ route }: { route: string[] }) {
  const { state, connected } = useLive()
  const [page, kind, id] = route
  if (!state)
    return <main className="page waiting">{!connected && <p>Your server cannot be reached. Is Tailscale on?</p>}</main>

  let content
  const computer = state.computers.find((entry) => entry.id === id)
  const plug = state.plugs.find((entry) => entry.id === id)
  if (page === 'activity') content = <Activity />
  else if (page === 'settings') {
    if (kind === 'bridge') content = <BridgeSettings bridge={state.bridge} />
    else if (kind === 'computer' && !id) content = <AddComputer state={state} />
    else if (kind === 'computer' && computer) content = <ComputerSettings key={id} computer={computer} state={state} />
    else if (kind === 'plug' && !id) content = <AddPlug plugs={state.plugs} />
    else if (kind === 'plug' && plug) content = <PlugSettings plug={plug} />
    else content = <Settings state={state} />
  } else content = <Remote state={state} errand={page === 'do' ? route.slice(1).join('/') : ''} />

  return (
    <>
      {!connected && <p className="offline" role="status">Reconnecting to your server</p>}
      {content}
    </>
  )
}
