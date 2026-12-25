import { useEffect, useState } from 'react'
import { call, explain, post } from '../api'
import { Icon } from '../icons'
import { buttonColours } from '../look'
import type { Snapshot } from '../types'
import { Key, Page, Row, useNotify } from '../ui'
import { STATES } from './Laptop'

const HERE = '#/settings/widget'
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

  const connect = async () => location.assign(appLink((await post<{ key: string }>('/api/widget')).key))
  return (
    <Page title="Widget" back="#/settings">
      <Preview state={state} />
      {!onAndroid && <p>The widget is for Android. Open this page on an Android phone to add it.</p>}
      <section>
        <h2>1. Install</h2>
        <p>It is a small app that comes from your own server, not from a store. That is why Android asks whether your browser may install apps.</p>
        <a className={`key${connected ? '' : ' main'}`} href="/api/widget/rawmote.apk" download="rawmote-widget.apk">
          <Icon name="save" /> Download
        </a>
      </section>
      <section>
        <h2>2. Connect</h2>
        {connected ? (
          <>
            <Row icon="check" title="Connected" />
            <p className="aside">
              Connect again after you have chosen another colour. If the widget stops reacting on a Xiaomi, Redmi or POCO phone, allow Background autostart for it in the settings of the phone.
            </p>
          </>
        ) : (
          <p>Opens what you have installed. From there, the widget goes to your home screen.</p>
        )}
        <div className="keys">
          {onAndroid && <Key onPress={connect}>{connected ? 'Connect again' : 'Connect'}</Key>}
          {connected && <Key confirm="Tap again" onPress={() => call('DELETE', '/api/widget').then(load)}>Disconnect</Key>}
        </div>
      </section>
      <section>
        <h2>Just a button</h2>
        <p>Works without installing anything: hold the Rawmote icon on your home screen, then drag <b>Turn on</b> next to it.</p>
      </section>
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
        <span className={up ? 'on' : ''}><Icon name="power" size={26} /></span>
        {(plug || !computer) && <span className={plug?.on !== false ? 'on' : ''}><Icon name="plug" size={26} /></span>}
        <b>{computer?.name ?? 'Laptop'}</b>
        <small>{STATES[computer?.state ?? 'on']}{up && `, ${computer?.battery?.percent ?? 84} %`}</small>
      </div>
    </div>
  )
}
