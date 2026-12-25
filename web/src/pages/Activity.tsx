import { useEffect, useState } from 'react'
import { call, explain } from '../api'
import { clock, day, useNow } from '../time'
import type { Activity as Entry } from '../types'
import { Group, Page } from '../ui'

export function Activity() {
  const now = useNow(60)
  const [entries, setEntries] = useState<Entry[] | null>(null)
  const [problem, setProblem] = useState('')

  useEffect(() => {
    call<Entry[]>('GET', '/api/activity').then(setEntries, (error) => setProblem(explain(error)))
  }, [])

  const days = Object.entries(Object.groupBy(entries ?? [], (entry) => day(entry.at, now)))
  return (
    <Page title="Activity">
      {problem && <p>{problem}</p>}
      {entries?.length === 0 && <p className="quiet">Nothing has happened yet.</p>}
      {days.map(([name, list]) => (
        <Group key={name} title={name}>
          <ol>
            {list!.map((entry) => (
              <li key={entry.id} className="row">
                <time>{clock(entry.at)}</time>
                <span className="row-text">{entry.text}</span>
              </li>
            ))}
          </ol>
        </Group>
      ))}
    </Page>
  )
}
