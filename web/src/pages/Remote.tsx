import { useEffect, useRef, useState } from 'react'
import { call, post } from '../api'
import { Icon } from '../icons'
import { unlock } from '../passkey'
import { clock, moment, useNow } from '../time'
import type { Bridge, Check, Computer, DownAction, Plug, Snapshot, Watch } from '../types'
import { Key, Row, Toggle, useAction, useNotify } from '../ui'
import { Laptop } from './Laptop'
import { NewWatch } from './NewWatch'
import { FirstSteps } from './FirstSteps'

const CHOSEN = 'rawmote.computer'
const CUT_PLUG = 'rawmote.cutPlug'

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
    <main className="page remote">
      <header>
        <h1>Rawmote</h1>
        <a className="round" href="#/activity" aria-label="Activity">
          <Icon name="history" />
        </a>
        <a className="round" href="#/settings" aria-label="Settings">
          <Icon name="settings" />
        </a>
      </header>

      {state.computers.length > 1 && (
        <nav className="computers" aria-label="Computers">
          {state.computers.map((c) => (
            <button key={c.id} aria-pressed={c === computer} onClick={() => choose(c.id)}>
              {c.name}
            </button>
          ))}
        </nav>
      )}

      {computer ? (
        <>
          <section className="scene">
            <h2>{computer.name}</h2>
            <Laptop computer={computer} />
            {linked && <PlugRow plug={linked} computer={computer} />}
          </section>
          <div className="panel">
            {computer.watch && <Watching watch={computer.watch} />}
            <Controls key={computer.id} computer={computer} plug={linked} bridge={state.bridge} turnOn={() => turnOn(computer.id)} />
          </div>
        </>
      ) : (
        <FirstSteps state={state} />
      )}

      {others.length > 0 && (
        <section className="others">
          {others.map((plug) => (
            <PlugRow key={plug.id} plug={plug} />
          ))}
        </section>
      )}
    </main>
  )
}

interface ControlsProps {
  computer: Computer
  plug?: Plug
  bridge: Bridge
  turnOn: () => Promise<void>
}

function Controls({ computer, plug, bridge, turnOn }: ControlsProps) {
  const { id, job, watch, state } = computer
  const [choosing, setChoosing] = useState(false)
  const [cutPlug, setCutPlug] = useState(() => localStorage.getItem(CUT_PLUG) !== 'no')

  const down = (action: DownAction, force = false) => post(`/api/computers/${id}/down`, { action, force, cutPlug: !!plug && cutPlug })
  const stopWatching = () => call('DELETE', `/api/watches/${watch!.id}`)

  const lampKey = (text: string, onPress: () => Promise<void>) => (
    <Key kind="lamp" icon="power" onPress={onPress}>{text}</Key>
  )

  if (job?.error) {
    const dismiss = () => post(`/api/computers/${id}/dismiss`)
    let retry
    if (job.kind === 'up' || job.step === 'returning') retry = lampKey(job.kind === 'up' ? 'Try again' : 'Turn on', turnOn)
    else if (job.step === 'plug')
      retry = plug && <Key kind="main" icon="plug" onPress={() => post(`/api/plugs/${plug.id}`, { on: false }).then(dismiss)}>Switch the plug off</Key>
    else if (job.canForce)
      retry = (
        <Key kind="main" confirm="Lose unsaved work?" onPress={() => down(job.action!, true)}>
          {job.action === 'restart' ? 'Restart anyway' : 'Shut down anyway'}
        </Key>
      )
    else retry = <Key kind="main" onPress={() => down(job.action!)}>Try again</Key>
    return (
      <section className="controls pad">
        {retry}
        <Key onPress={dismiss}>Leave it</Key>
      </section>
    )
  }

  if (watch?.status === 'leaving') return <section className="controls pad">{lampKey('Keep it on', stopWatching)}</section>
  if (job?.step === 'plug' && job.kind === 'down' && plug)
    return (
      <section className="controls pad">
        <Key icon="plug" onPress={() => post(`/api/plugs/${plug.id}`, { on: true })}>Keep the plug on</Key>
      </section>
    )
  if (job) return null

  const canUnlock = isWaiting(computer) && computer.unlock
  const canSleep = computer.power?.sleep !== 'none'
  // Behind the lock screen, programs cannot ask what to do with unsaved work, so Windows only goes down by force.
  const byForce = state === 'locked'
  const sure = byForce ? 'Lose unsaved work?' : 'Tap again'
  const unlockKey = <Key kind="main" icon="fingerprint" onPress={() => unlock(id)}>Unlock</Key>

  if (watch)
    return (
      <section className="controls pad">
        {isDown(computer) ? lampKey('Turn on', turnOn) : canUnlock && unlockKey}
        <div className="keys">
          {state === 'on' && (
            <Key kind="main" icon="eye" disabled={!watch.nextCheckAt} onPress={() => post(`/api/watches/${watch.id}/look`)}>
              {watch.nextCheckAt ? 'Look now' : 'Looking'}
            </Key>
          )}
          <Key icon="close" onPress={stopWatching}>Stop watching</Key>
        </div>
      </section>
    )

  if (isDown(computer)) return <section className="controls pad">{lampKey('Turn on', turnOn)}</section>

  const keepCutPlug = (on: boolean) => {
    localStorage.setItem(CUT_PLUG, on ? 'yes' : 'no')
    setCutPlug(on)
  }
  return (
    <section className="controls">
      {state === 'on' && <Row icon="eye" title="Switch off when finished" note="Watches a download or a job for you" onPress={() => setChoosing(true)} />}
      {plug && (
        <Row icon="plug" title="Plug off as well" note="Once the computer is down">
          <Toggle label="Plug off as well" on={cutPlug} onChange={keepCutPlug} />
        </Row>
      )}
      <div className="pad">
        {canUnlock ? unlockKey : canSleep ? (
          <Key kind="main" icon="moon" onPress={() => down('sleep')}>Sleep</Key>
        ) : (
          <Key kind="main" icon="power" confirm={sure} onPress={() => down('shutdown', byForce)}>Shut down</Key>
        )}
        <div className="keys">
          {canUnlock && canSleep && <Key icon="moon" onPress={() => down('sleep')}>Sleep</Key>}
          {(canUnlock || canSleep) && <Key icon="power" confirm={sure} onPress={() => down('shutdown', byForce)}>Shut down</Key>}
          <Key icon="restart" confirm={sure} onPress={() => down('restart', byForce)}>Restart</Key>
          {state === 'on' && <Key icon="lock" onPress={() => post(`/api/computers/${id}/lock`)}>Lock</Key>}
        </div>
      </div>
      {choosing && <NewWatch computer={computer} plug={plug} bridge={bridge} onClose={() => setChoosing(false)} />}
    </section>
  )
}

/** With a computer, it is the plug that computer hangs on. */
function PlugRow({ plug, computer }: { plug: Plug; computer?: Computer }) {
  const { busy, run } = useAction()
  const [asking, setAsking] = useState(false)
  // Without a battery, cutting the power is pulling the plug on a running computer.
  const risky = !!computer && plug.on && !isDown(computer) && !computer.battery

  const flip = (on: boolean) => {
    if (!on && risky && !asking) {
      setAsking(true)
      setTimeout(() => setAsking(false), 3500)
      return
    }
    setAsking(false)
    void run(() => post(`/api/plugs/${plug.id}`, { on }))
  }
  const note = asking
    ? `${computer?.name} is on and has no battery. Tap again to cut its power.`
    : plug.online === false
      ? 'Not answering'
      : plug.on === null
        ? 'Asking the plug'
        : plug.on
          ? plug.watts === null ? 'On' : `On, ${plug.watts && plug.watts < 10 ? plug.watts.toFixed(1) : Math.round(plug.watts)} W`
          : 'Off'

  return (
    <div className={`plug${computer ? ' wired' : ''}${plug.on && plug.online !== false ? ' live' : ''}`}>
      <Row icon="plug" title={plug.name} note={note}>
        <Toggle label={plug.name} on={!!plug.on} disabled={busy} onChange={flip} />
      </Row>
    </div>
  )
}

const VERDICTS: Record<Check['verdict'], string> = {
  finished: 'Finished',
  working: '',
  stuck: 'Needs you',
  unseen: 'Not on the screen',
  gone: '',
  blind: 'Could not look',
  no_answer: 'Could not ask',
}

function Watching({ watch }: { watch: Watch }) {
  const now = useNow(10)
  const [showAll, setShowAll] = useState(false)
  const looks = showAll ? watch.checks : watch.checks.slice(0, 3)
  const then = `${watch.thenDo === 'sleep' ? 'sleep' : 'shut down'}${watch.cutPlug ? ', then plug off' : ''}`
  const plan =
    watch.status === 'second_look' ? 'Looks finished. Rawmote looks a second time to be sure.'
    : watch.status === 'leaving' || watch.status === 'powering_down' ? `Finished. Next: ${then}.`
    : watch.nextCheckAt ? `Next look at ${clock(watch.nextCheckAt)}. When finished: ${then}.`
    : 'Looking at the screen now.'
  return (
    <section className="watching">
      <h3>{watch.goal || 'Waiting until everything is finished'}</h3>
      <p>{plan}</p>
      <ol>
        {looks.map((check) => (
          <li key={check.id} className={check.verdict}>
            <time>{moment(check.at, now)}</time>
            <span>
              {VERDICTS[check.verdict] && <b>{VERDICTS[check.verdict]}. </b>}
              {check.seen}
            </span>
          </li>
        ))}
      </ol>
      {looks.length < watch.checks.length && (
        <button className="more" onClick={() => setShowAll(true)}>
          Earlier looks
        </button>
      )}
    </section>
  )
}
