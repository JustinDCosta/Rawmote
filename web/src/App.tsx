import { useSyncExternalStore } from 'react'
import { session } from './api'
import { useLive } from './live'
import { Activity } from './pages/Activity'
import { Appearance } from './pages/Appearance'
import { BridgeSettings } from './pages/BridgeSettings'
import { AddComputer, ComputerSettings } from './pages/ComputerSettings'
import { Phones } from './pages/Phones'
import { AddPlug, PlugSettings } from './pages/PlugSettings'
import { Remote } from './pages/Remote'
import { Settings } from './pages/Settings'
import { Welcome } from './pages/Welcome'
import { useRoute } from './route'
import { Messages, Spinner } from './ui'

export function App() {
  const route = useRoute()
  const token = useSyncExternalStore(session.subscribe, () => session.token)
  return <Messages>{token ? <SignedIn route={route} /> : <Welcome code={route[0] === 'join' ? (route[1] ?? '') : ''} />}</Messages>
}

function SignedIn({ route }: { route: string[] }) {
  const { state, connected } = useLive()
  const [page, kind, id] = route
  if (!state) return <main className="page waiting">{!connected && <p>Your server cannot be reached. Is Tailscale on?</p>}</main>

  let content
  const computer = state.computers.find((entry) => entry.id === id)
  const plug = state.plugs.find((entry) => entry.id === id)
  if (page === 'activity') content = <Activity />
  else if (page === 'settings') {
    if (kind === 'bridge') content = <BridgeSettings bridge={state.bridge} />
    else if (kind === 'appearance') content = <Appearance />
    else if (kind === 'phones') content = <Phones />
    else if (kind === 'computer' && !id) content = <AddComputer state={state} />
    else if (kind === 'computer' && computer) content = <ComputerSettings key={id} computer={computer} state={state} />
    else if (kind === 'plug' && !id) content = <AddPlug />
    else if (kind === 'plug' && plug) content = <PlugSettings plug={plug} />
    else content = <Settings state={state} />
  } else content = <Remote state={state} errand={page === 'do' ? route.slice(1).join('/') : ''} />

  return (
    <>
      {!connected && (
        <p className="offline" role="status">
          <Spinner /> Reconnecting
        </p>
      )}
      {content}
    </>
  )
}
