import { useEffect, useState } from 'react'
import { call, post } from '../api'
import type { Plug } from '../types'
import { Field, Key, Page, Row, useNotify } from '../ui'

interface Found {
  deviceId: string
  name: string
  key: string
  online: boolean
}

/** Local control needs a key that only the maker's app knows. Signing in to it by QR code hands the key over. */
export function AddPlug({ plugs }: { plugs: Plug[] }) {
  const notify = useNotify()
  const [userCode, setUserCode] = useState('')
  const [qr, setQr] = useState<{ qr: string; png: string }>()
  const [found, setFound] = useState<Found[]>()

  useEffect(() => {
    if (!qr || found) return
    let stopped = false
    let timer = 0
    const ask = async () => {
      try {
        const { devices } = await call<{ devices: Found[] | null }>('GET', '/api/smart-life/devices')
        if (stopped) return
        if (devices) return setFound(devices)
      } catch (error) {
        if (stopped) return
        notify((error as Error).message)
        return setQr(undefined)
      }
      timer = window.setTimeout(ask, 2500)
    }
    void ask()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [qr, found])

  if (found)
    return (
      <Page title="Add a plug" back="#/settings">
        {found.length === 0 && <p>There are no devices in that Smart Life account. Add the plug in the Smart Life app first.</p>}
        {found.map((device) => (
          <Row key={device.deviceId} icon="plug" title={device.name} note={device.online ? undefined : 'Not connected to the Wi-Fi at the moment'}>
            <Key
              kind="main"
              onPress={async () => {
                await post('/api/plugs', { name: device.name, deviceId: device.deviceId, key: device.key })
                location.hash = '#/'
              }}
            >
              Add
            </Key>
          </Row>
        ))}
      </Page>
    )

  if (qr)
    return (
      <Page title="Add a plug" back="#/settings">
        <ol className="steps">
          <li>Save this picture, or show it on another screen.</li>
          <li>In Smart Life, tap <b>+</b> at the top right, then <b>Scan</b>. Scan the code, or pick the saved picture.</li>
          <li>Confirm. This page continues by itself.</li>
        </ol>
        <img className="qr" alt="QR code for the Smart Life app" src={qr.png} />
        <a className="key main" href={qr.png} download="rawmote-smart-life.png">Save the picture</a>
      </Page>
    )

  return (
    <Page title="Add a plug" back="#/settings">
      {plugs.length === 0 && <p>Rawmote switches the plug directly over your home network. It needs the plug's key from the <b>Smart Life</b> app once.</p>}
      <ol className="steps">
        <li>Add the plug in the Smart Life app, if it is not there yet. Plugs sold as LSC Smart Connect work in Smart Life too.</li>
        <li>In Smart Life, open <b>Me</b>, the settings at the top right, <b>Account and Security</b>, <b>User Code</b>.</li>
      </ol>
      <Field label="User Code">
        <input value={userCode} autoCapitalize="none" autoComplete="off" spellCheck={false} onChange={(event) => setUserCode(event.target.value)} />
      </Field>
      <Key kind="main" disabled={userCode.trim().length < 3} onPress={async () => setQr(await post('/api/smart-life/begin', { userCode: userCode.trim() }))}>
        Continue
      </Key>
    </Page>
  )
}

export function PlugSettings({ plug }: { plug: Plug }) {
  return (
    <Page title={plug.name} back="#/settings">
      <p>{plug.online === false ? 'The plug is not answering. Is it still on the Wi-Fi?' : 'The plug answers on your home network.'}</p>
      <section>
        <h2>Remove</h2>
        <p>Rawmote forgets this plug and its key. It keeps working in the Smart Life app.</p>
        <Key
          confirm="Tap again to remove"
          onPress={async () => {
            await call('DELETE', `/api/plugs/${plug.id}`)
            location.hash = '#/settings'
          }}
        >
          Remove {plug.name}
        </Key>
      </section>
    </Page>
  )
}
