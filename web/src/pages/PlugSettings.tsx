import { useEffect, useState } from 'react'
import { call, post } from '../api'
import type { Plug } from '../types'
import { Button, Group, Page, Row, useAction, useConfirm, useNotify } from '../ui'
import { reading } from './Remote'

interface Found {
  deviceId: string
  name: string
  key: string
  online: boolean
}

/** Local control needs a key that only the maker's app knows. Signing in to it by QR code hands the key over. */
export function AddPlug() {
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
      <Page title="Add Plug" back="#/settings">
        {found.length === 0 && <p>There are no devices in that Smart Life account. Add the plug in the Smart Life app first.</p>}
        <Group>
          {found.map((device) => (
            <Row key={device.deviceId} title={device.name} note={device.online ? undefined : 'Not on the Wi-Fi at the moment'}>
              <Button
                kind="small"
                onPress={async () => {
                  await post('/api/plugs', { name: device.name, deviceId: device.deviceId, key: device.key })
                  location.hash = '#/'
                }}
              >
                Add
              </Button>
            </Row>
          ))}
        </Group>
      </Page>
    )

  if (qr)
    return (
      <Page title="Add Plug" back="#/settings">
        <Group footer="This page goes on by itself once you have confirmed.">
          <ol className="cell-text steps">
            <li>Save this picture, or show it on another screen.</li>
            <li>In Smart Life, tap <b>+</b> at the top right, then <b>Scan</b>. Scan the code, or pick the saved picture.</li>
          </ol>
          <div className="cell-text">
            <img className="qr" alt="QR code for the Smart Life app" src={qr.png} />
          </div>
        </Group>
        <a className="button main" href={qr.png} download="rawmote-smart-life.png">Save the Picture</a>
      </Page>
    )

  return (
    <Page title="Add Plug" back="#/settings">
      <Group footer="Rawmote needs the plug's key from Smart Life once. After that it switches the plug directly over your home network.">
        <ol className="cell-text steps">
          <li>Add the plug in the Smart Life app. Plugs sold as LSC Smart Connect work there too.</li>
          <li>In Smart Life, open <b>Me</b>, the settings at the top right, <b>Account and Security</b>, <b>User Code</b>.</li>
        </ol>
        <Row title="User Code">
          <input aria-label="User Code" value={userCode} autoCapitalize="none" autoComplete="off" spellCheck={false} onChange={(event) => setUserCode(event.target.value)} />
        </Row>
      </Group>
      <div className="buttons">
        <Button kind="main" disabled={userCode.trim().length < 3} onPress={async () => setQr(await post('/api/smart-life/begin', { userCode: userCode.trim() }))}>
          Continue
        </Button>
      </div>
    </Page>
  )
}

export function PlugSettings({ plug }: { plug: Plug }) {
  const ask = useConfirm()
  const { run } = useAction()
  const remove = async () => {
    if (!(await ask({ title: `Remove ${plug.name}?`, text: 'It keeps working in the Smart Life app.', action: 'Remove' }))) return
    void run(async () => {
      await call('DELETE', `/api/plugs/${plug.id}`)
      location.hash = '#/settings'
    })
  }
  return (
    <Page title={plug.name} back="#/settings">
      <Group footer={plug.online === false ? 'Is it still plugged in and on the Wi-Fi?' : undefined}>
        <Row title="Status" value={reading(plug)} />
      </Group>
      <Group>
        <Row kind="danger" title="Remove Plug" onPress={() => void remove()} />
      </Group>
    </Page>
  )
}
