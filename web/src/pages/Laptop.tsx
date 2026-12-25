import { useEffect, useState, type ReactNode } from 'react'
import { picture } from '../api'
import { Icon } from '../icons'
import { clock, countdown, longDay, useNow } from '../time'
import type { Computer } from '../types'
import { Spinner } from '../ui'

/** The computer as it stands there. Its display shows what the real one is doing. */
export function Laptop({ computer }: { computer?: Computer }) {
  return (
    <div className="laptop">
      <div className="lid">{computer ? <Display computer={computer} /> : <div className="screen"><Desktop /></div>}</div>
      <div className="deck" />
    </div>
  )
}

function Display({ computer: { state, job, watch } }: { computer: Computer }) {
  const now = useNow(1)
  const shots = watch?.checks[0]?.shots ?? []
  const leaving = watch?.status === 'leaving' && watch.downAt
  const working = job && !job.error && job.step !== 'plug'

  // It lights up when the computer turns on, not each time somebody comes back to this page.
  const [before] = useState(state)
  const [changed, setChanged] = useState(false)
  if (state !== before && !changed) setChanged(true)

  let picture: ReactNode
  if (state === 'on') picture = watch && shots.length ? <Screenshots watchId={watch.id} names={shots} /> : <Desktop />
  else if (state === 'locked' || state === 'signin') picture = <LockScreen now={now} />
  return (
    <div className={`screen${working || leaving ? ' dimmed' : ''}${changed ? ' changed' : ''}`}>
      {picture}
      {leaving ? (
        <div className="lock-screen">
          <time>{countdown(leaving, now)}</time>
        </div>
      ) : (
        (working || (job?.kind === 'up' && !job.error)) && <Spinner />
      )}
    </div>
  )
}

const Wallpaper = () => (
  <svg className="wallpaper" viewBox="0 0 160 100" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
    <path d="M0 58C28 34 58 30 92 46s50 14 68-6v60H0Z" />
    <path d="M0 74c24-20 54-20 84-6s54 12 76-8v40H0Z" />
    <path d="M0 90c30-16 62-12 90-4s50 8 70-6v20H0Z" />
  </svg>
)

const Desktop = () => (
  <>
    <Wallpaper />
    <div className="taskbar" aria-hidden="true">
      <i /><i /><i /><i /><i />
    </div>
  </>
)

const LockScreen = ({ now }: { now: number }) => (
  <>
    <Wallpaper />
    <div className="lock-screen" aria-hidden="true">
      <time>{clock(now)}</time>
      <span>{longDay(now)}</span>
    </div>
  </>
)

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

  if (!address) return <Desktop />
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
              <Icon name="close" size={20} />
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
