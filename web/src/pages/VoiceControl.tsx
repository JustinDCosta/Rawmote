import { useEffect, useState } from 'react'
import { call, explain, post } from '../api'
import type { Computer, Snapshot } from '../types'
import { CopyRow, Key, Page, Row, Toggle, useAction, useNotify } from '../ui'

const HERE = '#/settings/voice'

/** What the server tells about Google Home, or null if Google cannot reach it. */
interface Home {
  clientId: string
  clientSecret: string
  authorizeUrl: string
  tokenUrl: string
  commandUrl: string
  links: number
}

function useGoogleHome() {
  const notify = useNotify()
  const [home, setHome] = useState<Home | null>()
  const load = () => call<{ home: Home | null }>('GET', '/api/google').then((answer) => setHome(answer.home), (error) => notify(explain(error)))
  useEffect(() => void load(), [])
  return { home, load }
}

export function VoiceControl({ state: { computers, plugs } }: { state: Snapshot }) {
  const { home } = useGoogleHome()
  // A computer without a battery loses its power together with the plug, before it could shut down.
  const able = computers.filter((computer) => computer.plugId && computer.battery)
  const plugOf = (computer: Computer) => plugs.find((plug) => plug.id === computer.plugId)?.name
  return (
    <Page title="Voice control" back="#/settings">
      <p>Say “Turn on Laptop” to Google Home, and the plug and the computer turn on. Say “Turn off Laptop”, and it shuts down.</p>
      {able.length > 0 && (
        <>
          <Options
            title="Follow the plug"
            computers={able}
            option="followPlug"
            note={plugOf}
            footer="Whatever switches the plug then switches the computer too: Google Home, Smart Life, a timer, or the button on the plug. Someone at the computer has 30 seconds to say no."
          />
          <section>
            <h2>In the Google Home app</h2>
            <ol className="steps">
              <li>Under <b>Devices</b>, tap <b>Add</b>, then <b>Works with Google Home</b>. Choose <b>Smart Life</b> and sign in.</li>
              <li>Rename the plug to what you want to say, such as <b>Laptop</b> or <b>PC</b>.</li>
              <li>For words of your own, such as “Let’s get to work”, add an automation that turns it on.</li>
            </ol>
          </section>
        </>
      )}
      <section>
        <h2>More commands</h2>
        <Row title="Google Home" note={home === undefined ? 'Checking' : home?.links ? 'Linked' : 'Not linked'} to={`${HERE}/google`} />
        <p className="aside">Sleep, restart and lock by voice, and ask whether the computer is on. Takes about 15 minutes to set up.</p>
      </section>
      {computers.length > 0 && (
        <Options
          title="Shut down when locked"
          computers={computers}
          option="forceLocked"
          footer="Unsaved work is lost then, because open programs cannot ask about it. Otherwise you get a notification and decide yourself."
        />
      )}
    </Page>
  )
}

interface OptionsProps {
  title: string
  footer: string
  computers: Computer[]
  option: 'followPlug' | 'forceLocked'
  note?: (computer: Computer) => string | undefined
}

function Options({ title, footer, computers, option, note }: OptionsProps) {
  const { busy, run } = useAction()
  return (
    <section>
      <h2>{title}</h2>
      {computers.map((computer) => (
        <Row key={computer.id} title={computer.name} note={note?.(computer)}>
          <Toggle label={`${title}: ${computer.name}`} on={computer[option]} disabled={busy} onChange={(on) => void run(() => call('PATCH', `/api/computers/${computer.id}`, { [option]: on }))} />
        </Row>
      ))}
      <p className="aside">{footer}</p>
    </section>
  )
}

export function GoogleHome({ computers }: { computers: Computer[] }) {
  const { home, load } = useGoogleHome()
  const [made, setMade] = useState<{ code: string; minutes: number }>()
  const name = computers[0]?.name ?? 'Laptop'

  if (!home)
    return (
      <Page title="Google Home" back={HERE}>
        {home === null && (
          <>
            <p>Your server has no public address yet, and Google’s servers have to be able to reach it. Only what they need becomes reachable, not this app.</p>
            <a className="key main" href="https://github.com/JustinDCosta/Rawmote#more-commands-with-google-home" target="_blank">How to set one up</a>
          </>
        )}
      </Page>
    )
  return (
    <Page title="Google Home" back={HERE}>
      {home.links > 0 && (
        <section>
          <h2>What you can say</h2>
          {[`Turn on ${name}`, `Turn off ${name}`, `Is ${name} on?`, `Activate Sleep ${name}`, `Activate Restart ${name}`, `Activate Lock ${name}`].map((phrase) => (
            <Row key={phrase} title={`“${phrase}”`} />
          ))}
          <p className="aside">Automations in the Google Home app can start any of these with words of your own.</p>
        </section>
      )}
      <section>
        <h2>1. Google’s console</h2>
        <ol className="steps">
          <li>Create a project, then choose <b>Add cloud-to-cloud integration</b>.</li>
          <li>Call it <b>Rawmote</b>. As device types, choose <b>Switch</b> and <b>Scene</b>. Add the icon.</li>
          <li>Copy these values into the fields with the same names. Leave everything else as it is, and save.</li>
        </ol>
        <Row title="Open the console" end="open" to="https://console.home.google.com/projects" />
        <Row title="Save the icon" end="save" to="/icon-144.png" download="rawmote.png" />
        <CopyRow title="OAuth Client ID" text={home.clientId} />
        <CopyRow title="Client Secret" text={home.clientSecret} secret />
        <CopyRow title="Authorization URL" text={home.authorizeUrl} />
        <CopyRow title="Token URL" text={home.tokenUrl} />
        <CopyRow title="Cloud Fulfillment URL" text={home.commandUrl} />
        <p className="aside">Nobody else can use the project, so it does not have to be published.</p>
      </section>
      <section>
        <h2>2. The Google Home app</h2>
        <ol className="steps">
          <li>Under <b>Devices</b>, tap <b>Add</b>, then <b>Works with Google Home</b>. Choose <b>[test] Rawmote</b>.</li>
          <li>A page asks for a code. Get it here.</li>
        </ol>
        {made ? (
          <>
            <CopyRow title="Code" text={made.code} />
            <p className="aside">The code works once, for {made.minutes} minutes.</p>
          </>
        ) : (
          <Key kind="main" onPress={async () => setMade(await post('/api/google/code'))}>Get a code</Key>
        )}
      </section>
      {home.links > 0 && (
        <section>
          <h2>Unlink</h2>
          <p>Google Home cannot control anything any more. Your computers stay there until you remove them in the Google Home app.</p>
          <Key confirm="Tap again to unlink" onPress={() => call('DELETE', '/api/google').then(load)}>Unlink Google Home</Key>
        </section>
      )}
    </Page>
  )
}
