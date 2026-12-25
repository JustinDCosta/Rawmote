import { useState } from 'react'
import { call } from '../api'
import type { Bridge } from '../types'
import { Button, Group, Page, Row, useNotify } from '../ui'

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
    <Page title="Screen Reading" back="#/settings">
      <Group
        title="OmniBridge"
        footer={
          seen === null ? 'Decides from a screenshot whether a job is finished. Make a key for Rawmote in OmniBridge, under Keys.'
          : seen ? 'This model sees the screenshots.'
          : 'Pictures do not reach this model. Rawmote sends the text on the screen instead, which is enough for downloads and terminals.'
        }
      >
        <Row title="Address">
          <input aria-label="Address" type="url" value={url} autoComplete="off" onChange={(event) => setUrl(event.target.value)} />
        </Row>
        <Row title="Key">
          <input aria-label="Key" type="password" value={key} placeholder={bridge.hasKey ? 'Saved' : 'Required'} autoComplete="off" onChange={(event) => setKey(event.target.value)} />
        </Row>
        {bridge.models.length > 0 && (
          <Row title="Model" icon="choose">
            <select aria-label="Model" value={model} onChange={(event) => setModel(event.target.value)}>
              {bridge.models.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </Row>
        )}
      </Group>
      <div className="buttons">
        <Button kind="main" disabled={!url.trim() || (!key.trim() && !bridge.hasKey)} onPress={save}>Save and Test</Button>
      </div>
    </Page>
  )
}
