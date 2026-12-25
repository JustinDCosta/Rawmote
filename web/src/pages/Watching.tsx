import { useState } from 'react'
import { call, post } from '../api'
import { clock, moment, useNow } from '../time'
import type { Check, Watch } from '../types'
import { Button, Group, Row } from '../ui'

const VERDICTS: Record<Check['verdict'], string> = {
  finished: 'Finished',
  working: '',
  stuck: 'Needs you',
  unseen: 'Not on the screen',
  gone: '',
  blind: 'Could not look',
  no_answer: 'Could not ask',
}

/** What it is waiting for, and what it has seen so far. */
export function Watching({ watch, canLook }: { watch: Watch; canLook: boolean }) {
  const now = useNow(10)
  const [showAll, setShowAll] = useState(false)
  const looks = showAll ? watch.checks : watch.checks.slice(0, 2)
  const then = `${watch.thenDo === 'sleep' ? 'sleep' : 'shutdown'}${watch.cutPlug ? ', then plug off' : ''}`
  const over = watch.status === 'leaving' || watch.status === 'powering_down'
  const plan =
    watch.status === 'second_look' ? 'Looks finished. Checking once more to be sure.'
    : over ? `Next: ${then}.`
    : watch.nextCheckAt ? `Next check at ${clock(watch.nextCheckAt)}. When finished: ${then}.`
    : 'Looking at the screen.'
  return (
    <>
      <Group title={over ? 'Finished' : 'Waiting For'} footer={plan}>
        <div className="cell-text">
          <p className="goal">{watch.goal || 'Everything to finish'}</p>
          {looks.length > 0 && (
            <ol className="look">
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
          )}
        </div>
        {looks.length < watch.checks.length && <Row kind="action" title="Show Earlier Checks" onPress={() => setShowAll(true)} />}
      </Group>
      {!over && (
        <div className="buttons">
          <Button onPress={() => call('DELETE', `/api/watches/${watch.id}`)}>Stop</Button>
          {canLook && <Button working={!watch.nextCheckAt} onPress={() => post(`/api/watches/${watch.id}/look`)}>Check Now</Button>}
        </div>
      )}
    </>
  )
}
