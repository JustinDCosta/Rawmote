import { useEffect, useState } from 'react'
import { call, explain, post, session } from '../api'
import { moment, useNow } from '../time'
import type { Phone } from '../types'
import { Button, CopyText, Group, Page, Row, useAction, useConfirm } from '../ui'

export function Phones() {
  const now = useNow(60)
  const ask = useConfirm()
  const { run } = useAction()
  const [phones, setPhones] = useState<Phone[]>([])
  const [problem, setProblem] = useState('')
  const [invitation, setInvitation] = useState<{ code: string; link: string; qr: string; minutes: number }>()
  const load = () => call<Phone[]>('GET', '/api/phones').then(setPhones, (error) => setProblem(explain(error)))
  useEffect(() => void load(), [])

  const leave = async () => {
    if (!(await ask({ title: 'Sign out?', text: 'Your fingerprint signs you in again.', action: 'Sign Out' }))) return
    await post('/api/sign-out').catch(() => {})
    session.close()
  }
  const remove = async (phone: Phone) => {
    if (await ask({ title: `Remove ${phone.label}?`, text: 'It cannot sign in any more.', action: 'Remove' }))
      void run(() => call('DELETE', `/api/phones/${phone.id}`).then(load))
  }
  return (
    <Page title="Phones" back="#/settings">
      {problem && <p>{problem}</p>}
      <Group footer="These can sign in with their fingerprint.">
        {phones.map((phone) => (
          <Row key={phone.id} title={phone.label} note={phone.isThis ? 'This phone' : phone.usedAt ? `Last used ${moment(phone.usedAt, now)}` : 'Not used yet'}>
            {!phone.isThis && <Button kind="small" onPress={() => remove(phone)}>Remove</Button>}
          </Row>
        ))}
        {!invitation && <Row kind="action" title="Add Phone" onPress={() => void run(async () => setInvitation(await post('/api/phones/code')))} />}
      </Group>
      {invitation && (
        <Group title="Add Phone" footer={`The other phone must be on your Tailscale network. The code works once, for ${invitation.minutes} minutes.`}>
          <div className="cell-text">
            <img className="qr" alt="Join link as a QR code" src={svgAddress(invitation.qr)} />
          </div>
          <CopyText name="Rawmote" text={invitation.link} />
        </Group>
      )}
      <Group>
        <Row kind="danger" title="Sign Out" onPress={() => void leave()} />
      </Group>
    </Page>
  )
}

const svgAddress = (svg: string) => `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`
