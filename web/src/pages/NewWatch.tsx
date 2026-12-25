import { useState } from 'react'
import { post } from '../api'
import type { Bridge, Computer, Plug } from '../types'
import { Button, Group, Row, Segments, Sheet, Switch } from '../ui'

const LAST = 'rawmote.watch'
const TITLE = 'Turn Off When Finished'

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

export function NewWatch({ computer, plug, bridge, onGone }: { computer: Computer; plug?: Plug; bridge: Bridge; onGone: () => void }) {
  const canSleep = computer.power?.sleep !== 'none'
  const [plan, setPlan] = useState(() => (canSleep ? lastPlan() : { ...lastPlan(), thenDo: 'shutdown' as const }))
  const change = (part: Partial<Plan>) => setPlan({ ...plan, ...part })

  const begin = async () => {
    await post(`/api/computers/${computer.id}/watch`, { ...plan, cutPlug: plan.cutPlug && !!plug })
    localStorage.setItem(LAST, JSON.stringify(plan))
  }

  if (!bridge.hasKey)
    return (
      <Sheet title={TITLE} onGone={onGone}>
        {() => (
          <>
            <p>Rawmote shows the screen of {computer.name} to a model, which decides whether the job is done. Choose one first.</p>
            <a className="button main" href="#/settings/bridge">Choose a Model</a>
          </>
        )}
      </Sheet>
    )

  return (
    <Sheet title={TITLE} onGone={onGone}>
      {(close) => (
        <>
          <Group title="What Has to Finish?" footer="Optional. Without it, Rawmote goes by what is running on the screen.">
            <div className="cell-text">
              <textarea
                aria-label="What has to finish?"
                maxLength={1000}
                value={plan.goal}
                placeholder="Forza is installed and Steam shows the Play button"
                onChange={(event) => change({ goal: event.target.value })}
              />
            </div>
          </Group>
          <Group title="Check the Screen Every">
            <div className="cell-text">
              <Segments
                label="Check the screen every"
                value={plan.everyMinutes}
                options={[[5, '5 min'], [15, '15 min'], [30, '30 min'], [60, '1 hour']]}
                onChange={(everyMinutes) => change({ everyMinutes })}
              />
            </div>
          </Group>
          <Group title="Then" footer="The screen stays on and unlocked until then. You get two minutes to object.">
            {canSleep && (
              <div className="cell-text">
                <Segments label="Then" value={plan.thenDo} options={[['sleep', 'Sleep'], ['shutdown', 'Shut Down']]} onChange={(thenDo) => change({ thenDo })} />
              </div>
            )}
            {plug && (
              <Row title="Turn Plug Off Too">
                <Switch label="Turn plug off too" on={plan.cutPlug} onChange={(cutPlug) => change({ cutPlug })} />
              </Row>
            )}
          </Group>
          <Button kind="main" onPress={() => begin().then(close)}>Start</Button>
        </>
      )}
    </Sheet>
  )
}
