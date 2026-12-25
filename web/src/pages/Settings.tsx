import { useEffect, useState } from 'react'
import { call, explain, post, session } from '../api'
import { THEMES, useLook } from '../look'
import { notificationState, turnOffNotifications, turnOnNotifications } from '../notifications'
import { moment, useNow } from '../time'
import type { Phone, Snapshot } from '../types'
import { CopyText, Key, Page, Row, Toggle, useAction } from '../ui'

export function Settings({ state }: { state: Snapshot }) {
  const { theme, colour } = useLook()
  const [service] = state.services
  return (
    <Page title="Settings">
      <section>
        <h2>Computers</h2>
        {state.computers.map((computer) => (
          <Row key={computer.id} icon="laptop" title={computer.name} note={computer.os ?? undefined} to={`#/settings/computer/${computer.id}`} />
        ))}
        <Row title="Add a computer" to="#/settings/computer" />
      </section>
      <section>
        <h2>Plugs</h2>
        {state.plugs.map((plug) => (
          <Row key={plug.id} icon="plug" title={plug.name} note={plug.online === false ? 'Not answering' : undefined} to={`#/settings/plug/${plug.id}`} />
        ))}
        <Row title="Add a plug" to="#/settings/plug" />
      </section>
      <section>
        <h2>Watching and listening</h2>
        <Row icon="eye" title="Screen reading" note={service?.name ?? 'Not set up'} to="#/settings/reading" />
        <Row icon="voice" title="Voice control" note="With Google Home" to="#/settings/voice" />
      </section>
      <section>
        <h2>This phone</h2>
        <Row icon="contrast" title="Appearance" note={`${THEMES.find(([name]) => name === theme)?.[1]}, ${colour}`} to="#/settings/appearance" />
        <Row icon="widget" title="Widget" note="For the home screen" to="#/settings/widget" />
        <Notifications />
      </section>
      <Phones />
      <p className="aside">Rawmote {state.version}</p>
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
    on: 'When a job is finished or needs you',
    off: 'When a job is finished or needs you',
  }
  return (
    <Row icon="bell" title="Notifications" note={state && notes[state]}>
      <Toggle
        label="Notifications"
        on={state === 'on'}
        disabled={busy || !state || state === 'unavailable' || state === 'blocked'}
        onChange={(on) => run(() => (on ? turnOnNotifications() : turnOffNotifications()).finally(refresh))}
      />
    </Row>
  )
}

function Phones() {
  const now = useNow(60)
  const [phones, setPhones] = useState<Phone[]>([])
  const [problem, setProblem] = useState('')
  const [invitation, setInvitation] = useState<{ code: string; link: string; qr: string; minutes: number }>()
  const load = () => call<Phone[]>('GET', '/api/phones').then(setPhones, (error) => setProblem(explain(error)))
  useEffect(() => void load(), [])

  const leave = async () => {
    await post('/api/sign-out').catch(() => {})
    session.close()
  }
  return (
    <section>
      <h2>Phones that can sign in</h2>
      {problem && <p>{problem}</p>}
      {phones.map((phone) => (
        <Row
          key={phone.id}
          icon="phone"
          title={phone.label}
          note={phone.isThis ? 'This phone' : phone.usedAt ? `Last used ${moment(phone.usedAt, now)}` : 'Not used yet'}
        >
          {phone.isThis ? (
            <Key onPress={leave}>Sign out</Key>
          ) : (
            <Key confirm="Tap again" onPress={() => call('DELETE', `/api/phones/${phone.id}`).then(load)}>Remove</Key>
          )}
        </Row>
      ))}
      {invitation ? (
        <div className="invitation">
          <p>Scan this with the other phone. It must be on your Tailscale network. The code works once, for {invitation.minutes} minutes.</p>
          <img className="qr" alt="Join link as a QR code" src={svgAddress(invitation.qr)} />
          <CopyText name="Rawmote" text={invitation.link} />
        </div>
      ) : (
        <Key onPress={async () => setInvitation(await post('/api/phones/code'))}>Add another phone</Key>
      )}
    </section>
  )
}

const svgAddress = (svg: string) => `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`
