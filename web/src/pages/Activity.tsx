import { useEffect, useState } from 'react'
import { call, explain } from '../api'
import { clock, day, useNow } from '../time'
import type { Activity as Entry } from '../types'
import { Page } from '../ui'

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
      {entries?.length === 0 && <p>Nothing has happened yet.</p>}
      {days.map(([name, list]) => (
        <section className="log" key={name}>
          <h2>{name}</h2>
          <ol>
            {list!.map((entry) => (
              <li key={entry.id}>
                <time>{clock(entry.at)}</time>
                <span>{entry.text}</span>
              </li>
            ))}
          </ol>
        </section>
      ))}
    </Page>
  )
}
