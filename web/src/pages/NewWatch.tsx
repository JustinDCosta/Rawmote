import { useState } from 'react'
import { post } from '../api'
import type { Bridge, Computer, Plug } from '../types'
import { Choice, Field, Key, Row, Sheet, Toggle } from '../ui'

const LAST = 'rawmote.watch'

interface Plan {
  goal: string
  everyMinutes: number
  thenDo: 'sleep' | 'shutdown'
  cutPlug: boolean
}

const usual: Plan = { goal: '', everyMinutes: 15, thenDo: 'sleep', cutPlug: true }

function lastPlan(): Plan {
  try {
    return { ...usual, ...JSON.parse(localStorage.getItem(LAST) ?? '{}') }
  } catch {
    return usual
  }
}

export function NewWatch({ computer, plug, bridge, onClose }: { computer: Computer; plug?: Plug; bridge: Bridge; onClose: () => void }) {
  const canSleep = computer.power?.sleep !== 'none'
  const [plan, setPlan] = useState(() => (canSleep ? lastPlan() : { ...lastPlan(), thenDo: 'shutdown' as const }))
  const change = (part: Partial<Plan>) => setPlan({ ...plan, ...part })

  const begin = async () => {
    await post(`/api/computers/${computer.id}/watch`, { ...plan, cutPlug: plan.cutPlug && !!plug })
    localStorage.setItem(LAST, JSON.stringify(plan))
    onClose()
  }

  if (!bridge.hasKey)
    return (
      <Sheet title="Switch off when finished" onClose={onClose}>
        <p>Rawmote shows the screen of the computer to a model on your OmniBridge, which decides whether the job is done. OmniBridge is not connected yet.</p>
        <a className="key main" href="#/settings/bridge">Connect OmniBridge</a>
      </Sheet>
    )

  return (
    <Sheet title="Switch off when finished" onClose={onClose}>
      <Field label="What has to be finished?" hint="Leave it empty and Rawmote goes by whatever is running on the screen.">
        <textarea
          rows={2}
          maxLength={1000}
          value={plan.goal}
          placeholder="Forza is downloaded and installed, and Steam shows the Play button"
          onChange={(event) => change({ goal: event.target.value })}
        />
      </Field>
      <Choice
        label="Look at the screen every"
        value={plan.everyMinutes}
        options={[[5, '5 min'], [15, '15 min'], [30, '30 min'], [60, '1 hour']]}
        onChange={(everyMinutes) => change({ everyMinutes })}
      />
      {canSleep && <Choice label="Then" value={plan.thenDo} options={[['sleep', 'Sleep'], ['shutdown', 'Shut down']]} onChange={(thenDo) => change({ thenDo })} />}
      {plug && (
        <Row icon="plug" title="Plug off as well" note={canSleep ? undefined : 'After the shutdown'}>
          <Toggle label="Plug off as well" on={plan.cutPlug} onChange={(cutPlug) => change({ cutPlug })} />
        </Row>
      )}
      <p className="aside">The screen stays on and unlocked while Rawmote is watching. You get two minutes to object before anything is switched off.</p>
      <Key kind="main" icon="eye" onPress={begin}>Start watching</Key>
    </Sheet>
  )
}
