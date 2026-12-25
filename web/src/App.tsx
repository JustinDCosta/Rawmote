import { useSyncExternalStore } from 'react'
import { session } from './api'
import { useLive } from './live'
import { Activity } from './pages/Activity'
import { Appearance } from './pages/Appearance'
import { AddComputer, ComputerSettings } from './pages/ComputerSettings'
import { Phones } from './pages/Phones'
import { AddPlug, PlugSettings } from './pages/PlugSettings'
import { Remote } from './pages/Remote'
import { AddService, NewService, ScreenReading, ServiceSettings } from './pages/ScreenReading'
import { Settings } from './pages/Settings'
import { GoogleHome, VoiceControl } from './pages/VoiceControl'
import { Welcome } from './pages/Welcome'
import { Widget } from './pages/Widget'
import { useRoute } from './route'
import { Messages, Spinner } from './ui'

export function App() {
  const route = useRoute()
  const token = useSyncExternalStore(session.subscribe, () => session.token)
  return <Messages>{token ? <SignedIn route={route} /> : <Welcome code={route[0] === 'join' ? (route[1] ?? '') : ''} />}</Messages>
}

function SignedIn({ route }: { route: string[] }) {
  const { state, connected } = useLive()
  const [page, kind, id, what] = route
  if (!state) return <main className="page waiting">{!connected && <p>Your server cannot be reached. Is Tailscale on?</p>}</main>

  let content
  const computer = state.computers.find((entry) => entry.id === id)
  const plug = state.plugs.find((entry) => entry.id === id)
  const service = state.services.find((entry) => entry.id === id)
  if (page === 'activity') content = <Activity />
  else if (page === 'settings') {
    if (kind === 'appearance') content = <Appearance />
    else if (kind === 'phones') content = <Phones />
    else if (kind === 'computer' && !id) content = <AddComputer state={state} />
    else if (kind === 'computer' && computer) content = <ComputerSettings key={id} computer={computer} state={state} />
    else if (kind === 'reading' && id === 'new') content = what ? <NewService key={what} kind={what} /> : <AddService />
    else if (kind === 'reading' && service) content = <ServiceSettings key={id} service={service} />
    else if (kind === 'reading') content = <ScreenReading services={state.services} />
    else if (kind === 'voice' && id === 'google') content = <GoogleHome computers={state.computers} />
    else if (kind === 'voice') content = <VoiceControl state={state} />
    else if (kind === 'widget') content = <Widget state={state} missing={id === 'missing'} />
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
