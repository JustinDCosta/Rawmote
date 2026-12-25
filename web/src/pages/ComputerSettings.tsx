import { useState } from 'react'
import { call, post } from '../api'
import type { Computer, Snapshot } from '../types'
import { CopyText, Field, Key, Page, Row, useAction } from '../ui'

export function AddComputer({ state }: { state: Snapshot }) {
  const [before] = useState(() => state.computers.map((computer) => computer.id))
  const [made, setMade] = useState<{ command: string; minutes: number }>()
  const added = state.computers.find((computer) => !before.includes(computer.id))

  if (added)
    return (
      <Page title="Add a computer" back="#/settings">
        <p>{added.name} is connected.</p>
        <a className="key main" href={`#/settings/computer/${added.id}`}>See whether it is ready to be woken</a>
      </Page>
    )
  return (
    <Page title="Add a computer" back="#/settings">
      <p>Rawmote needs a small program on the computer. It works on Windows 10 and 11.</p>
      {made ? (
        <>
          <ol className="steps">
            <li>On the computer, open the Start menu, type <b>PowerShell</b> and press Enter.</li>
            <li>Paste this command and press Enter. Windows asks for permission once.</li>
          </ol>
          <CopyText name="Rawmote" text={made.command} />
          <p className="aside">The computer must be on your home network for this. The command works for {made.minutes} minutes. This page notices when the computer is connected.</p>
        </>
      ) : (
        <Key kind="main" onPress={async () => setMade(await post('/api/computers/code'))}>Get the command</Key>
      )}
    </Page>
  )
}

export function ComputerSettings({ computer, state }: { computer: Computer; state: Snapshot }) {
  const { busy, run } = useAction()
  const [name, setName] = useState(computer.name)
  const path = `/api/computers/${computer.id}`
  const rename = () => (name.trim() && name.trim() !== computer.name ? call('PATCH', path, { name: name.trim() }) : undefined)

  return (
    <Page title={computer.name} back="#/settings">
      <section>
        <Field label="Name">
          <input value={name} maxLength={60} onChange={(event) => setName(event.target.value)} />
        </Field>
        <Field label="Plugged into">
          <select disabled={busy} value={computer.plugId ?? ''} onChange={(event) => void run(() => call('PATCH', path, { plugId: event.target.value || null }))}>
            <option value="">No plug</option>
            {state.plugs.map((plug) => (
              <option key={plug.id} value={plug.id}>{plug.name}</option>
            ))}
          </select>
        </Field>
        {name.trim() !== computer.name && <Key kind="main" disabled={!name.trim()} onPress={rename}>Save the name</Key>}
      </section>
      <Readiness computer={computer} />
      <section>
        <h2>Unlocking with your fingerprint</h2>
        {computer.unlock ? (
          <p>Set up. After you add another phone, run the command below again so that the computer knows it.</p>
        ) : (
          <p>Not set up. On the computer, open PowerShell as administrator and run this. It asks for your Windows password once and keeps it, encrypted, on that computer only.</p>
        )}
        <CopyText name="Rawmote" text={'& "$env:ProgramFiles\\Rawmote\\RawmoteAgent.exe" unlock'} />
      </section>
      <section>
        <h2>Remove</h2>
        <p>Rawmote forgets this computer. To remove the program as well, uninstall Rawmote in the Windows settings.</p>
        <Key
          confirm="Tap again to remove"
          onPress={async () => {
            await call('DELETE', path)
            location.hash = '#/settings'
          }}
        >
          Remove {computer.name}
        </Key>
      </section>
    </Page>
  )
}

/** Everything that has to be right before a wake signal can work, as far as Windows can tell. */
function Readiness({ computer }: { computer: Computer }) {
  const { power, macs } = computer
  return (
    <section>
      <h2>Turning it on from afar</h2>
      {power ? (
        <>
          <Row icon={macs.length ? 'check' : 'close'} title="Network cable" note={macs.length ? `Wired card ${macs[0]}` : 'No wired network card found. Wake signals do not travel over Wi-Fi.'} />
          <Row icon={power.wake ? 'check' : 'close'} title="Windows lets the network card wake it" note={power.wake ? undefined : 'Run the install command again to switch this on.'} />
          <Row
            icon={power.fastStartup ? 'close' : 'check'}
            title="Fast Startup is off"
            note={power.fastStartup ? 'Many computers cannot be woken after a shutdown while it is on. Run the install command again to switch it off.' : undefined}
          />
          <Row
            icon={power.sleep === 'none' ? 'close' : 'check'}
            title={power.sleep === 'hibernate' ? 'Sleep saves everything to the disk' : power.sleep === 'standby' ? 'Sleep' : 'This computer has no sleep it can be woken from'}
            note={power.sleep === 'hibernate' ? 'This computer has no deep sleep, so Rawmote uses hibernation. Waking takes a little longer.' : undefined}
          />
          <p className="aside">One thing Windows cannot see: Wake on LAN has to be enabled in the BIOS too. It is often under Power or Advanced.</p>
        </>
      ) : (
        <p>Known once the computer has been connected.</p>
      )}
    </section>
  )
}
