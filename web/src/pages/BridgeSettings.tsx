import { useState } from 'react'
import { call } from '../api'
import type { Bridge } from '../types'
import { Field, Key, Page, useNotify } from '../ui'

export function BridgeSettings({ bridge }: { bridge: Bridge }) {
  const notify = useNotify()
  const [url, setUrl] = useState(bridge.url)
  const [key, setKey] = useState('')
  const [model, setModel] = useState(bridge.model)
  const [seen, setSeen] = useState(bridge.hasKey ? bridge.seesPictures : null)

  const save = async () => {
    const answer = await call<Bridge>('PATCH', '/api/bridge', { url, model, ...(key.trim() && { key: key.trim() }) })
    setKey('')
    setModel(answer.model)
    setSeen(answer.seesPictures)
    notify('OmniBridge is connected.')
  }
  return (
    <Page title="OmniBridge" back="#/settings">
      <p>Decides from a screenshot whether a job is finished. Make a key for Rawmote in OmniBridge, under Keys.</p>
      <Field label="Address">
        <input type="url" value={url} autoComplete="off" onChange={(event) => setUrl(event.target.value)} />
      </Field>
      <Field label="Key" hint={bridge.hasKey ? 'A key is saved. Leave this empty to keep it.' : undefined}>
        <input type="password" value={key} autoComplete="off" onChange={(event) => setKey(event.target.value)} />
      </Field>
      {bridge.models.length > 0 && (
        <Field label="Model">
          <select value={model} onChange={(event) => setModel(event.target.value)}>
            {bridge.models.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </Field>
      )}
      {seen !== null && (
        <p className="aside">
          {seen
            ? 'This model sees the screenshots.'
            : 'Pictures do not reach this model. Rawmote reads the text on the screen itself and sends that, which is enough for downloads and terminals but not for things without text.'}
        </p>
      )}
      <Key kind="main" disabled={!url.trim() || (!key.trim() && !bridge.hasKey)} onPress={save}>Save and test</Key>
    </Page>
  )
}
