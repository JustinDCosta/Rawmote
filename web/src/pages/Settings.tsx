import { useEffect, useState } from 'react'
import { useLook, THEMES } from '../look'
import { notificationState, turnOffNotifications, turnOnNotifications } from '../notifications'
import type { Computer, Snapshot } from '../types'
import { Group, Page, Row, Switch, useAction } from '../ui'
import { reading } from './Remote'

const SHORT: Record<Computer['state'], string> = { on: 'On', locked: 'Locked', signin: 'Signed out', asleep: 'Asleep', off: 'Off', lost: 'Not connected' }

export function Settings({ state: { computers, plugs, services, version } }: { state: Snapshot }) {
  const { theme } = useLook()
  return (
    <Page title="Settings">
      <Group title="Devices">
        {computers.map((computer) => (
          <Row key={computer.id} icon="laptop" colour="#8e8e93" title={computer.name} value={SHORT[computer.state]} to={`#/settings/computer/${computer.id}`} />
        ))}
        {plugs.map((plug) => (
          <Row key={plug.id} icon="plug" colour="#ff9500" title={plug.name} value={reading(plug)} to={`#/settings/plug/${plug.id}`} />
        ))}
        <Row kind="action" title="Add Computer" to="#/settings/computer" />
        <Row kind="action" title="Add Plug" to="#/settings/plug" />
      </Group>
      <Group>
        <Row icon="eye" colour="#5e5ce6" title="Screen Reading" value={services[0]?.name ?? 'Not set up'} to="#/settings/reading" />
        <Row icon="voice" colour="#34c759" title="Voice Control" to="#/settings/voice" />
        <Row icon="phone" colour="#0a84ff" title="Phones" to="#/settings/phones" />
      </Group>
      <Group title="This Phone">
        <Row icon="contrast" colour="light-dark(#1c1c1e, #636366)" title="Appearance" value={THEMES.find(([name]) => name === theme)?.[1]} to="#/settings/appearance" />
        <Notifications />
      </Group>
      <p className="quiet version">Rawmote {version}</p>
    </Page>
  )
}

function Notifications() {
  const [state, setState] = useState<Awaited<ReturnType<typeof notificationState>>>()
  const { busy, run } = useAction()
  const refresh = () => notificationState().then(setState)
  useEffect(() => void refresh(), [])

  const notes = {
    unavailable: 'Install Rawmote on the home screen first',
    blocked: 'Blocked in the settings of your browser',
    on: undefined,
    off: undefined,
  }
  return (
    <Row icon="bell" colour="#ff3b30" title="Notifications" note={state && notes[state]}>
      <Switch
        label="Notifications"
        on={state === 'on'}
        disabled={busy || !state || state === 'unavailable' || state === 'blocked'}
        onChange={(on) => run(() => (on ? turnOnNotifications() : turnOffNotifications()).finally(refresh))}
      />
    </Row>
  )
}
