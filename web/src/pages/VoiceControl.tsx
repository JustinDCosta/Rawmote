import { useEffect, useState } from 'react'
import { call, explain, post } from '../api'
import type { Computer, Snapshot } from '../types'
import { CopyRow, Group, Page, Row, Switch, useAction, useConfirm, useNotify } from '../ui'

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
    <Page title="Voice Control" back="#/settings">
      <p>Say “Turn on Laptop” to Google Home, and the plug and the computer turn on. Say “Turn off Laptop”, and it shuts down.</p>
      {able.length > 0 && (
        <>
          <Options
            title="Follow the Plug"
            computers={able}
            option="followPlug"
            note={plugOf}
            footer="Whatever switches the plug then switches the computer too: Google Home, Smart Life, a timer, or the button on the plug. Someone at the computer has 30 seconds to say no."
          />
          <Group title="In the Google Home App">
            <ol className="cell-text steps">
              <li>Under <b>Devices</b>, tap <b>Add</b>, then <b>Works with Google Home</b>. Choose <b>Smart Life</b> and sign in.</li>
              <li>Rename the plug to what you want to say, such as <b>Laptop</b> or <b>PC</b>.</li>
              <li>For words of your own, such as “Let’s get to work”, add an automation that turns it on.</li>
            </ol>
          </Group>
        </>
      )}
      <Group title="More Commands" footer="Sleep, restart and lock by voice, and ask whether the computer is on. Takes about 15 minutes to set up.">
        <Row title="Google Home" value={home === undefined ? '' : home?.links ? 'Linked' : 'Not linked'} to={`${HERE}/google`} />
      </Group>
      {computers.length > 0 && (
        <Options
          title="Shut Down When Locked"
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
  const { run } = useAction()
  return (
    <Group title={title} footer={footer}>
      {computers.map((computer) => (
        <Row key={computer.id} title={computer.name} note={note?.(computer)}>
          <Switch label={`${title}: ${computer.name}`} on={computer[option]} onChange={(on) => void run(() => call('PATCH', `/api/computers/${computer.id}`, { [option]: on }))} />
        </Row>
      ))}
    </Group>
  )
}

export function GoogleHome({ computers }: { computers: Computer[] }) {
  const { home, load } = useGoogleHome()
  const { run } = useAction()
  const ask = useConfirm()
  const [made, setMade] = useState<{ code: string; minutes: number }>()
  const name = computers[0]?.name ?? 'Laptop'

  const unlink = async () => {
    if (!(await ask({ title: 'Unlink Google Home?', text: 'It cannot control anything any more. Your computers stay in Google Home until you remove them there.', action: 'Unlink' }))) return
    void run(() => call('DELETE', '/api/google').then(load))
  }
  if (!home)
    return (
      <Page title="Google Home" back={HERE}>
        {home === null && (
          <Group footer="Google’s servers have to be able to reach yours. Only what they need becomes reachable, not this app.">
            <p className="cell-text">Your server has no public address yet.</p>
            <Row kind="action" title="How to Set One Up" icon="open" to="https://github.com/JustinDCosta/Rawmote#more-commands-with-google-home" />
          </Group>
        )}
      </Page>
    )
  return (
    <Page title="Google Home" back={HERE}>
      {home.links > 0 && (
        <Group title="Say" footer="Automations in the Google Home app can start any of these with words of your own.">
          {[`Turn on ${name}`, `Turn off ${name}`, `Is ${name} on?`, `Activate Sleep ${name}`, `Activate Restart ${name}`, `Activate Lock ${name}`].map((phrase) => (
            <Row key={phrase} title={`“${phrase}”`} />
          ))}
        </Group>
      )}
      <Group title="1. Google’s Console" footer="Nobody else can use the project, so it does not have to be published.">
        <ol className="cell-text steps">
          <li>Create a project, then choose <b>Add cloud-to-cloud integration</b>.</li>
          <li>Call it <b>Rawmote</b>. As device types, choose <b>Switch</b> and <b>Scene</b>. Add the icon.</li>
          <li>Copy these values into the fields with the same names. Leave everything else as it is, and save.</li>
        </ol>
        <Row kind="action" title="Open the Console" icon="open" to="https://console.home.google.com/projects" />
        <Row kind="action" title="Save the Icon" icon="save" to="/icon-144.png" download="rawmote.png" />
        <CopyRow title="OAuth Client ID" text={home.clientId} />
        <CopyRow title="Client Secret" text={home.clientSecret} secret />
        <CopyRow title="Authorization URL" text={home.authorizeUrl} />
        <CopyRow title="Token URL" text={home.tokenUrl} />
        <CopyRow title="Cloud Fulfillment URL" text={home.commandUrl} />
      </Group>
      <Group title="2. The Google Home App" footer={made ? `The code works once, for ${made.minutes} minutes.` : undefined}>
        <ol className="cell-text steps">
          <li>Under <b>Devices</b>, tap <b>Add</b>, then <b>Works with Google Home</b>. Choose <b>[test] Rawmote</b>.</li>
          <li>A page asks for a code. Get it here.</li>
        </ol>
        {made ? <CopyRow title="Code" text={made.code} /> : <Row kind="action" title="Get a Code" onPress={() => void run(async () => setMade(await post('/api/google/code')))} />}
      </Group>
      {home.links > 0 && (
        <Group>
          <Row kind="danger" title="Unlink Google Home" onPress={() => void unlink()} />
        </Group>
      )}
    </Page>
  )
}
