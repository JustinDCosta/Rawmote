import { useState } from 'react'
import { call, post } from '../api'
import type { Computer, Snapshot } from '../types'
import { Button, CopyText, Group, Mark, Page, Row, Switch, useAction, useConfirm } from '../ui'

export function AddComputer({ state }: { state: Snapshot }) {
  const [before] = useState(() => state.computers.map((computer) => computer.id))
  const [made, setMade] = useState<{ command: string; minutes: number }>()
  const added = state.computers.find((computer) => !before.includes(computer.id))

  if (added)
    return (
      <Page title="Add Computer" back="#/settings">
        <Group footer="Its settings show whether it is ready to be woken.">
          <Row title={`${added.name} is connected`} to={`#/settings/computer/${added.id}`} />
        </Group>
      </Page>
    )
  return (
    <Page title="Add Computer" back="#/settings">
      {made ? (
        <Group footer={`The computer must be on your home network. The command works for ${made.minutes} minutes. This page notices when the computer is connected.`}>
          <ol className="cell-text steps">
            <li>On the computer, open the Start menu, type <b>PowerShell</b> and press Enter.</li>
            <li>Paste this command and press Enter. Windows asks for permission once.</li>
          </ol>
          <CopyText name="Rawmote" text={made.command} />
        </Group>
      ) : (
        <>
          <p>Rawmote needs a small program on the computer. It works on Windows 10 and 11.</p>
          <div className="buttons">
            <Button kind="main" onPress={async () => setMade(await post('/api/computers/code'))}>Get the Command</Button>
          </div>
        </>
      )}
    </Page>
  )
}

export function ComputerSettings({ computer, state }: { computer: Computer; state: Snapshot }) {
  const { run } = useAction()
  const ask = useConfirm()
  const [name, setName] = useState(computer.name)
  const path = `/api/computers/${computer.id}`
  const change = (part: { name?: string; plugId?: string | null; cutPlug?: boolean }) => void run(() => call('PATCH', path, part))

  const rename = () => {
    if (!name.trim()) setName(computer.name)
    else if (name.trim() !== computer.name) change({ name: name.trim() })
  }
  const remove = async () => {
    if (!(await ask({ title: `Remove ${computer.name}?`, text: 'To remove the program as well, uninstall Rawmote in the Windows settings.', action: 'Remove' }))) return
    void run(async () => {
      await call('DELETE', path)
      location.hash = '#/settings'
    })
  }
  return (
    <Page title={computer.name} back="#/settings">
      <Group>
        <Row title="Name">
          <input
            aria-label="Name"
            value={name}
            maxLength={60}
            enterKeyHint="done"
            onChange={(event) => setName(event.target.value)}
            onBlur={rename}
            onKeyDown={(event) => event.key === 'Enter' && event.currentTarget.blur()}
          />
        </Row>
        <Row title="Plugged Into" icon="choose">
          <select aria-label="Plugged into" value={computer.plugId ?? ''} onChange={(event) => change({ plugId: event.target.value || null })}>
            <option value="">No plug</option>
            {state.plugs.map((plug) => (
              <option key={plug.id} value={plug.id}>{plug.name}</option>
            ))}
          </select>
        </Row>
      </Group>
      {computer.plugId && (
        <Group footer="Once the computer has gone to sleep or shut down.">
          <Row title="Turn Plug Off Too">
            <Switch label="Turn plug off too" on={computer.cutPlug} onChange={(cutPlug) => change({ cutPlug })} />
          </Row>
        </Group>
      )}
      <Readiness computer={computer} />
      <Group
        title="Unlocking With Your Fingerprint"
        footer={
          computer.unlock
            ? 'After you add another phone, run this on the computer again, in PowerShell as administrator.'
            : 'Run this on the computer, in PowerShell as administrator. It asks for your Windows password once and keeps it, encrypted, on that computer only.'
        }
      >
        <Row title={computer.unlock ? 'Set Up' : 'Not Set Up'}>
          <Mark good={!!computer.unlock} />
        </Row>
        <CopyText name="Rawmote" text={'& "$env:ProgramFiles\\Rawmote\\RawmoteAgent.exe" unlock'} />
      </Group>
      <Group>
        <Row kind="danger" title="Remove Computer" onPress={() => void remove()} />
      </Group>
    </Page>
  )
}

/** Everything that has to be right before a wake signal can work, as far as Windows can tell. */
function Readiness({ computer: { power, macs } }: { computer: Computer }) {
  if (!power) return <Group title="Turning On From Afar"><p className="cell-text">Known once the computer has been connected.</p></Group>
  const sleeps = { standby: undefined, hibernate: 'By hibernation. Waking takes a little longer.', none: 'It has no kind of sleep it can be woken from.' }
  return (
    <Group title="Turning On From Afar" footer="Windows cannot see one thing: Wake on LAN has to be on in the BIOS too, often under Power or Advanced.">
      <Row title="Network cable" note={macs.length ? undefined : 'No wired network card found. Wake signals do not travel over Wi-Fi.'}>
        <Mark good={macs.length > 0} />
      </Row>
      <Row title="Network card may wake it" note={power.wake ? undefined : 'Run the install command again to allow it.'}>
        <Mark good={power.wake} />
      </Row>
      <Row title="Fast Startup is off" note={power.fastStartup ? 'Many computers cannot be woken after a shutdown while it is on. Run the install command again to turn it off.' : undefined}>
        <Mark good={!power.fastStartup} />
      </Row>
      <Row title="Can sleep" note={sleeps[power.sleep]}>
        <Mark good={power.sleep !== 'none'} />
      </Row>
    </Group>
  )
}
