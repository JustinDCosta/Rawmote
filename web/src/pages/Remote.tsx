import { useEffect, useRef, useState } from 'react'
import { call, post } from '../api'
import { Icon, type IconName } from '../icons'
import { unlock } from '../passkey'
import { countdown, moment, useNow } from '../time'
import type { Battery, Computer, DownAction, Plug, Snapshot } from '../types'
import { Button, Group, Row, Switch, useAction, useConfirm, useNotify } from '../ui'
import { FirstSteps } from './FirstSteps'
import { Laptop } from './Laptop'
import { NewWatch } from './NewWatch'
import { Watching } from './Watching'

const CHOSEN = 'rawmote.computer'

const isDown = (computer: Computer) => ['asleep', 'off', 'lost'].includes(computer.state)
const isWaiting = (computer: Computer) => computer.state === 'locked' || computer.state === 'signin'

/** The remote control. `errand` is something to do right away, from a notification or an app shortcut. */
export function Remote({ state, errand }: { state: Snapshot; errand: string }) {
  const notify = useNotify()
  const { run } = useAction()
  const [chosen, setChosen] = useState(() => localStorage.getItem(CHOSEN))
  const turnedOn = useRef('')

  const computer = state.computers.find((c) => c.id === chosen) ?? state.computers[0]
  const linked = state.plugs.find((plug) => plug.id === computer?.plugId)
  const others = state.plugs.filter((plug) => !state.computers.some((c) => c.plugId === plug.id))

  const choose = (id: string) => {
    localStorage.setItem(CHOSEN, id)
    setChosen(id)
  }
  const turnOn = (id: string) => {
    turnedOn.current = id
    return post(`/api/computers/${id}/up`)
  }

  useEffect(() => {
    if (!errand) return
    location.replace('#/')
    const [what, id] = errand.split('/')
    const meant = what === 'up' ? computer : state.computers.find((c) => c.id === id || c.watch?.id === id)
    if (!meant) return notify('That is over already.')
    choose(meant.id)
    if (what === 'up' && isDown(meant)) void run(() => turnOn(meant.id))
    if (what === 'unlock' && isWaiting(meant)) void run(() => unlock(meant.id))
    if (what === 'keep') void run(() => call('DELETE', `/api/watches/${id}`).then(() => notify(`${meant.name} stays on.`)))
  }, [errand])

  // Turned on from here: ask for the fingerprint as soon as Windows is ready for it.
  useEffect(() => {
    const ready = state.computers.find((c) => c.id === turnedOn.current && !c.job && !isDown(c))
    if (!ready) return
    turnedOn.current = ''
    if (ready.unlock && isWaiting(ready)) void run(() => unlock(ready.id))
  }, [state])

  return (
    <main className="page home">
      <header>
        <h1>
          {computer?.name ?? 'Rawmote'}
          {state.computers.length > 1 && (
            <>
              <Icon name="choose" size={22} />
              <select aria-label="Computer" value={computer!.id} onChange={(event) => choose(event.target.value)}>
                {state.computers.map((c) => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select>
            </>
          )}
        </h1>
        <a className="round" href="#/activity" aria-label="Activity">
          <Icon name="clock" size={23} />
        </a>
        <a className="round" href="#/settings" aria-label="Settings">
          <Icon name="gear" size={23} />
        </a>
        {computer && <Status computer={computer} />}
      </header>

      <Laptop computer={computer} />
      <div className="controls">
        {computer ? (
          <Controls key={computer.id} computer={computer} plug={linked} hasModel={state.services.length > 0} turnOn={() => turnOn(computer.id)} />
        ) : (
          <FirstSteps state={state} />
        )}
        {others.length > 0 && (
          <Group>
            {others.map((plug) => (
              <PlugRow key={plug.id} plug={plug} />
            ))}
          </Group>
        )}
      </div>
    </main>
  )
}

export const STATES = { on: 'On', locked: 'Locked', signin: 'Signed out', asleep: 'Asleep', off: 'Off', lost: 'Not connected' }
const LEAVING = { sleep: 'Going to sleep', shutdown: 'Shutting down', restart: 'Restarting' }

function describe({ state, since, job, watch }: Computer, now: number): string {
  if (watch?.status === 'leaving' && watch.downAt) return `Finished. ${watch.thenDo === 'sleep' ? 'Sleeps' : 'Shuts down'} in ${countdown(watch.downAt, now)}`
  if (job && !job.error && job.step !== 'plug') return job.kind === 'up' ? 'Waking up' : LEAVING[job.action ?? 'sleep']
  if (job?.kind === 'up' && !job.error) return 'Turning on the plug'
  return state === 'lost' ? `Not connected, last seen ${moment(since, now)}` : `${STATES[state]} since ${moment(since, now)}`
}

function Status({ computer }: { computer: Computer }) {
  const now = useNow(1)
  const { job, state, battery } = computer
  const seconds = Math.floor(now - (job?.startedAt ?? now))
  return (
    <p className="status">
      <span aria-live="polite">{describe(computer, now)}</span>
      {/* Kept out of the part above, or a screen reader would count along. */}
      {job && !job.error && job.step !== 'plug' && seconds > 3 && <span className="quiet">{seconds} s</span>}
      {battery && state !== 'lost' && <BatteryLevel battery={battery} charging={battery.charging && !isDown(computer)} />}
    </p>
  )
}

function BatteryLevel({ battery: { percent }, charging }: { battery: Battery; charging: boolean }) {
  return (
    <span className="battery" aria-label={`Battery ${percent} %${charging ? ', charging' : ''}`}>
      {percent} %
      <svg viewBox="0 0 28 13" aria-hidden="true">
        <rect x="0.5" y="0.5" width="24" height="12" rx="4" fill="none" stroke="currentColor" opacity="0.45" />
        <path d="M26 4.4c1.300.4 1.300 3.800 0 4.200Z" fill="currentColor" opacity="0.5" />
        <rect className={charging ? 'charging' : percent <= 20 ? 'low' : ''} x="2" y="2" width={Math.max(3, percent * 0.21)} height="9" rx="2.5" fill="currentColor" />
      </svg>
    </span>
  )
}

interface ControlsProps {
  computer: Computer
  plug?: Plug
  hasModel: boolean
  turnOn: () => Promise<void>
}

function Controls({ computer, plug, hasModel, turnOn }: ControlsProps) {
  const [planning, setPlanning] = useState(false)
  const { watch, state, job } = computer
  return (
    <>
      <div className="actions">
        <Actions computer={computer} plug={plug} turnOn={turnOn} />
      </div>
      {watch && <Watching watch={watch} canLook={state === 'on'} />}
      {(plug || (state === 'on' && !watch)) && (
        <Group>
          {plug && <PlugRow plug={plug} computer={computer} />}
          {state === 'on' && !watch && !job && (
            <Row icon="eye" colour="#5e5ce6" title="Turn Off When Finished" note="After a download or another job" onPress={() => setPlanning(true)} />
          )}
        </Group>
      )}
      {planning && <NewWatch computer={computer} plug={plug} hasModel={hasModel} onGone={() => setPlanning(false)} />}
    </>
  )
}

function Actions({ computer, plug, turnOn }: { computer: Computer; plug?: Plug; turnOn: () => Promise<void> }) {
  const { id, name, job, watch, state } = computer
  const down = (action: DownAction, force = false) => post(`/api/computers/${id}/down`, { action, force })

  if (job?.error) {
    const dismiss = () => post(`/api/computers/${id}/dismiss`)
    let retry
    if (job.kind === 'up' || job.step === 'returning') retry = <Button kind="main" icon="power" onPress={turnOn}>Try Again</Button>
    else if (job.step === 'plug')
      retry = plug && <Button kind="main" onPress={() => post(`/api/plugs/${plug.id}`, { on: false })}>Turn Plug Off</Button>
    else if (job.canForce)
      retry = (
        <Button
          kind="danger"
          confirm={{ title: `${job.action === 'restart' ? 'Restart' : 'Shut down'} ${name} anyway?`, text: 'Unsaved work on it will be lost.', action: job.action === 'restart' ? 'Restart' : 'Shut Down' }}
          onPress={() => down(job.action!, true)}
        >
          {job.action === 'restart' ? 'Force Restart' : 'Force Shut Down'}
        </Button>
      )
    else retry = <Button kind="main" onPress={() => down(job.action!)}>Try Again</Button>
    return (
      <>
        <Group>
          <div className="cell-text trouble">
            <Icon name="warning" size={22} />
            <div>
              <p>{job.error}</p>
              {job.kind === 'up' && <p className="quiet">Is the network cable in, and Wake on LAN on in the BIOS?</p>}
            </div>
          </div>
        </Group>
        <div className="buttons">
          <Button onPress={dismiss}>Dismiss</Button>
          {retry}
        </div>
      </>
    )
  }
  if (watch?.status === 'leaving') return <Button kind="main" onPress={() => call('DELETE', `/api/watches/${watch.id}`)}>Keep It On</Button>
  if (isDown(computer) || job?.kind === 'up') {
    if (job?.step === 'returning') return <Button working onPress={() => {}}>Restarting</Button>
    return <Button kind="main" icon="power" working={job?.kind === 'up'} onPress={turnOn}>{job?.kind === 'up' ? 'Turning On' : 'Turn On'}</Button>
  }

  // Behind the lock screen, programs cannot ask what to do with unsaved work, so Windows only goes down by force.
  const force = state === 'locked'
  const text = force ? 'Unsaved work on it will be lost.' : plug?.on && computer.cutPlug ? `${plug.name} turns off as well.` : undefined
  const tile = (icon: IconName, label: string, action: () => Promise<void>, question?: string) => (
    <TileButton icon={icon} label={label} disabled={!!job} onPress={action} confirm={question ? { title: `${question} ${name}?`, text: question === 'Restart' && !force ? undefined : text, action: label } : undefined} />
  )
  return (
    <>
      {isWaiting(computer) && computer.unlock && <Button kind="main" icon="fingerprint" disabled={!!job} onPress={() => unlock(id)}>Unlock</Button>}
      <div className="tiles">
        {computer.power?.sleep !== 'none' && tile('moon', 'Sleep', () => down('sleep'))}
        {tile('power', 'Shut Down', () => down('shutdown', force), 'Shut down')}
        {tile('restart', 'Restart', () => down('restart', force), 'Restart')}
        {state === 'on' && tile('lock', 'Lock', () => post(`/api/computers/${id}/lock`))}
      </div>
    </>
  )
}

interface TileButtonProps {
  icon: IconName
  label: string
  onPress: () => Promise<void>
  confirm?: Parameters<ReturnType<typeof useConfirm>>[0]
  disabled?: boolean
}

function TileButton({ icon, label, onPress, confirm, disabled }: TileButtonProps) {
  const { busy, run } = useAction()
  const ask = useConfirm()
  const press = async () => {
    if (!confirm || (await ask(confirm))) void run(onPress)
  }
  return (
    <button className="tile-button" disabled={disabled || busy} onClick={press}>
      <Icon name={icon} size={26} />
      {label}
    </button>
  )
}

/** With a computer, it is the plug that computer hangs on. */
function PlugRow({ plug, computer }: { plug: Plug; computer?: Computer }) {
  const now = useNow(1)
  const ask = useConfirm()
  const { busy, run } = useAction()
  const job = computer?.job
  const countingDown = job?.kind === 'down' && job.step === 'plug' && !job.error && job.until

  const flip = async (on: boolean) => {
    // Without a battery, cutting the power is pulling the plug on a running computer.
    const risky = !on && computer && !isDown(computer) && !computer.battery
    if (risky && !(await ask({ title: 'Cut the power?', text: `${computer.name} is on and has no battery.`, action: 'Turn Off' }))) return
    void run(() => post(`/api/plugs/${plug.id}`, { on }))
  }
  return (
    <Row icon="plug" colour="#ff9500" title={plug.name} note={countingDown ? `Off in ${countdown(countingDown, now)}` : reading(plug)}>
      {countingDown && <Button kind="small" disabled={busy} onPress={() => post(`/api/plugs/${plug.id}`, { on: true })}>Keep On</Button>}
      <Switch label={plug.name} on={!!plug.on} disabled={busy} onChange={flip} />
    </Row>
  )
}

export function reading({ online, on, watts }: Plug): string {
  if (online === false) return 'Not answering'
  if (on === null) return 'Checking'
  if (!on) return 'Off'
  return watts === null ? 'On' : `On, ${watts && watts < 10 ? watts.toFixed(1) : Math.round(watts)} W`
}
