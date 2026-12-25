import { useEffect, useState } from 'react'
import { call, explain, post } from '../api'
import { Icon } from '../icons'
import { buttonColours } from '../look'
import type { Snapshot } from '../types'
import { Group, Mark, Page, Row, useAction, useConfirm, useNotify } from '../ui'
import { STATES } from './Remote'

const HERE = '#/settings/widget'
const AFTERWARDS =
  'Connect again after you have chosen another colour for Rawmote. If the widget stops reacting on a Xiaomi, Redmi or POCO phone, allow Background Autostart for it in the settings of the phone.'
// Not a search for Android, because browsers on Android tablets do not mention it.
const onAndroid = !/Windows|Mac OS/.test(navigator.userAgent)

/** Leads to the app that shows the widget, or back here with a hint if that is not installed. */
function appLink(key: string): string {
  const values = new URLSearchParams({ server: location.origin, key, colours: buttonColours().join(',') })
  const otherwise = encodeURIComponent(`${location.origin}/${HERE}/missing`)
  return `intent://connect?${values}#Intent;scheme=rawmote;package=io.github.justindcosta.rawmote;S.browser_fallback_url=${otherwise};end`
}

export function Widget({ state, missing }: { state: Snapshot; missing: boolean }) {
  const notify = useNotify()
  const ask = useConfirm()
  const { run } = useAction()
  const [connected, setConnected] = useState(false)
  const load = () => call<{ connected: boolean }>('GET', '/api/widget').then((answer) => setConnected(answer.connected), (error) => notify(explain(error)))

  useEffect(() => {
    void load()
    // Whoever comes back from the other app wants to see that it worked.
    const look = () => document.visibilityState === 'visible' && void load()
    document.addEventListener('visibilitychange', look)
    return () => document.removeEventListener('visibilitychange', look)
  }, [])
  useEffect(() => {
    if (!missing) return
    location.replace(HERE)
    notify('Install the widget first.')
  }, [missing])

  const connect = () => run(async () => location.assign(appLink((await post<{ key: string }>('/api/widget')).key)))
  const disconnect = async () => {
    if (await ask({ title: 'Disconnect the widget?', text: 'It stays on your home screen, but it cannot show or control anything any more.', action: 'Disconnect' }))
      void run(() => call('DELETE', '/api/widget').then(load))
  }
  return (
    <Page title="Widget" back="#/settings">
      <Preview state={state} />
      {!onAndroid && <p>The widget is for Android. Open this page on an Android phone to add it.</p>}
      <Group title="1. Install" footer="It is a small app that comes from your own server, not from a store. That is why Android asks whether your browser may install apps.">
        <Row kind="action" title="Download" icon="save" to="/api/widget/rawmote.apk" download="rawmote-widget.apk" />
      </Group>
      <Group title="2. Connect" footer={connected ? AFTERWARDS : 'Opens what you have installed. From there, the widget goes to your home screen.'}>
        {connected && <Row title="Connected"><Mark good /></Row>}
        {onAndroid && <Row kind="action" title={connected ? 'Connect Again' : 'Connect'} icon="open" onPress={() => void connect()} />}
        {connected && <Row kind="danger" title="Disconnect" onPress={() => void disconnect()} />}
      </Group>
      <Group title="Just a Button" footer="Works without installing anything.">
        <p className="cell-text">Hold the Rawmote icon on your home screen, then drag <b>Turn On</b> next to it.</p>
      </Group>
    </Page>
  )
}

/** The widget as it will look, with the computer it will show. */
function Preview({ state: { computers, plugs } }: { state: Snapshot }) {
  const [computer] = computers
  const up = !computer || ['on', 'locked', 'signin'].includes(computer.state)
  const plug = plugs.find((entry) => entry.id === computer?.plugId)
  return (
    <div className="home-screen" aria-hidden="true">
      <div>
        <span className={up ? 'lit' : ''}><Icon name="power" size={26} /></span>
        {(plug || !computer) && <span className={plug?.on !== false ? 'lit plug' : ''}><Icon name="plug" size={26} /></span>}
        <b>{computer?.name ?? 'Laptop'}</b>
        <p>{STATES[computer?.state ?? 'on']}{up && `, ${computer?.battery?.percent ?? 84} %`}</p>
      </div>
    </div>
  )
}
