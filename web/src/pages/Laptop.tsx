import { useEffect, useState, type ReactNode } from 'react'
import { picture } from '../api'
import { Icon } from '../icons'
import { countdown, moment, useNow } from '../time'
import type { Computer, Job } from '../types'

export const STATES = { on: 'On', locked: 'Locked', signin: 'Signed out', asleep: 'Asleep', off: 'Off', lost: 'Not connected' }
const LEAVING = { sleep: 'Going to sleep', shutdown: 'Shutting down', restart: 'Restarting' }

/** The computer, drawn as what it is. Its screen shows how it is doing. */
export function Laptop({ computer }: { computer: Computer }) {
  const { state, job, watch } = computer
  const now = useNow(1)
  const up = state === 'on' || state === 'locked' || state === 'signin'
  const shots = watch?.checks[0]?.shots ?? []

  let screen: ReactNode
  if (job?.error) screen = <Trouble job={job} />
  else if (watch?.status === 'leaving' && watch.downAt)
    screen = <Words big={countdown(watch.downAt, now)} small={watch.thenDo === 'sleep' ? 'until it goes to sleep' : 'until it shuts down'} />
  else if (job) screen = <Progress job={job} now={now} />
  else if (watch && shots.length) screen = <Screenshots watchId={watch.id} names={shots} />
  else screen = <Resting computer={computer} now={now} />

  return (
    <Case lit={up && !job} light={up ? 'on' : state === 'asleep' ? 'breathing' : ''}>
      {screen}
    </Case>
  )
}

interface CaseProps {
  lit: boolean
  /** The little light at the front. */
  light: '' | 'on' | 'breathing'
  small?: boolean
  children?: ReactNode
}

export function Case({ lit, light, small, children }: CaseProps) {
  return (
    <div className={`laptop ${lit ? 'lit' : 'dark'}${small ? ' small' : ''}`}>
      <div className="screen" aria-live="polite">{children}</div>
      <div className="base">
        <i className={light} />
      </div>
    </div>
  )
}

export function Words({ big, small, note }: { big: ReactNode; small?: ReactNode; note?: ReactNode }) {
  return (
    <div className="words">
      <strong>{big}</strong>
      {small && <span>{small}</span>}
      {note && <small>{note}</small>}
    </div>
  )
}

function Resting({ computer, now }: { computer: Computer; now: number }) {
  const { state, since, battery } = computer
  const when = moment(since, now)
  return (
    <>
      <Words big={STATES[state]} small={state === 'lost' ? `Last seen ${when}` : `since ${when}`} />
      {battery && (
        <p className="battery">
          {battery.percent} %{battery.charging && state !== 'lost' ? ', charging' : ''}
        </p>
      )}
    </>
  )
}

function Progress({ job, now }: { job: Job; now: number }) {
  const seconds = Math.max(0, Math.floor(now - job.startedAt))
  const going = LEAVING[job.action ?? 'sleep']
  const words = {
    plug: job.kind === 'up' ? ['Turning on', 'Switching the plug on'] : ['Down', `The plug goes off in ${countdown(job.until ?? now, now)}`],
    signal: ['Waking up', `Wake signal sent, waiting for Windows. ${seconds} s`],
    asking: [going, ''],
    leaving: [going, `Waiting for Windows to finish. ${seconds} s`],
    returning: [going, `Waiting for Windows to come back. ${seconds} s`],
  }[job.step]
  return (
    <>
      <Words big={words[0]} small={words[1]} note={job.note} />
      <div className="running" />
    </>
  )
}

function Trouble({ job }: { job: Job }) {
  const big = { plug: 'Plug still on', signal: 'No answer', asking: 'Still on', leaving: 'Still on', returning: 'Not back yet' }
  return (
    <Words
      big={job.kind === 'up' ? 'No answer' : big[job.step]}
      small={job.error}
      note={job.kind === 'up' && 'Is the network cable in, and Wake on LAN switched on in the BIOS?'}
    />
  )
}

/** The newest look at the real screen. Several screens can be stepped through; a tap enlarges. */
function Screenshots({ watchId, names }: { watchId: string; names: string[] }) {
  const [chosen, choose] = useState(0)
  const [large, setLarge] = useState(false)
  const name = names[chosen] ?? names[0]!
  const [address, setAddress] = useState('')

  useEffect(() => {
    let current = true
    let made = ''
    picture(`/api/watches/${watchId}/shots/${name}`).then(
      (loaded) => {
        made = loaded
        current ? setAddress(loaded) : URL.revokeObjectURL(loaded)
      },
      () => {},
    )
    return () => {
      current = false
      if (made) setTimeout(() => URL.revokeObjectURL(made), 1000)
    }
  }, [watchId, name])

  if (!address) return null
  return (
    <>
      <button className="shot" aria-label="Enlarge the screenshot" onClick={() => setLarge(true)}>
        <img src={address} alt="The computer's screen at the last look" />
      </button>
      {names.length > 1 && (
        <div className="screens">
          {names.map((other, index) => (
            <button key={other} aria-label={`Screen ${index + 1}`} aria-pressed={index === chosen} onClick={() => choose(index)}>
              {index + 1}
            </button>
          ))}
        </div>
      )}
      {large && (
        <dialog className="viewer" ref={(dialog) => { if (dialog && !dialog.open) dialog.showModal() }} onClose={() => setLarge(false)}>
          <form method="dialog">
            <button className="round" aria-label="Close">
              <Icon name="close" />
            </button>
          </form>
          <div>
            <img src={address} alt="The computer's screen at the last look" />
          </div>
        </dialog>
      )}
    </>
  )
}
