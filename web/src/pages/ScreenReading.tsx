import { useEffect, useState } from 'react'
import { call, explain, post } from '../api'
import type { Offer, Service, ServiceDetails } from '../types'
import { Button, Group, Page, Row, useAction, useConfirm, useNotify } from '../ui'

const HERE = '#/settings/reading'
const TEXT_ONLY = 'Pictures do not reach this model. It gets the text on the screen instead, which is enough for most downloads and terminals.'

/** Services where the address is up to the owner. */
const isOwn = (kind: string) => kind === 'omnibridge' || kind === 'other'

export function ScreenReading({ services }: { services: Service[] }) {
  const { busy, run } = useAction()
  if (!services.length) return <AddService back="#/settings" />
  return (
    <Page title="Screen Reading" back="#/settings">
      {services.length > 1 && (
        <Group footer="If it does not answer, the others step in.">
          <Row title="Ask First" icon="choose">
            <select aria-label="Ask first" disabled={busy} value={services[0]!.id} onChange={(event) => void run(() => post(`/api/services/${event.target.value}/first`))}>
              {services.map(({ id, name }) => (
                <option key={id} value={id}>{name}</option>
              ))}
            </select>
          </Row>
        </Group>
      )}
      <Group title="Services" footer="While Rawmote waits for a job, a model looks at screenshots of the computer.">
        {services.map(({ id, name, model, seesPictures }) => (
          <Row key={id} title={name} note={seesPictures === false ? `${model}, text only` : model} to={`${HERE}/${id}`} />
        ))}
        <Row kind="action" title="Add Service" to={`${HERE}/new`} />
      </Group>
    </Page>
  )
}

function useOffers() {
  const notify = useNotify()
  const [offers, setOffers] = useState<Offer[]>([])
  useEffect(() => void call<Offer[]>('GET', '/api/services/offers').then(setOffers, (error) => notify(explain(error))), [])
  return offers
}

const nameOf = (offer: Offer) => offer.name || 'Other Address'

export function AddService({ back = HERE }: { back?: string }) {
  const offers = useOffers()
  return (
    <Page title={back === HERE ? 'Add Service' : 'Screen Reading'} back={back}>
      <p>While Rawmote waits for a job, a model looks at screenshots of the computer. Choose who runs that model.</p>
      {offers.length > 0 && (
        <Group>
          {offers.map((offer) => (
            <Row key={offer.kind} title={nameOf(offer)} note={offer.note} to={`${HERE}/new/${offer.kind}`} />
          ))}
        </Group>
      )}
    </Page>
  )
}

export function NewService({ kind }: { kind: string }) {
  const notify = useNotify()
  const offer = useOffers().find((entry) => entry.kind === kind)
  const [url, setUrl] = useState('')
  const [key, setKey] = useState('')
  if (!offer) return <Page title="Add Service" back={`${HERE}/new`}>{null}</Page>

  const own = isOwn(kind)
  const add = async () => {
    const { name, model, seesPictures } = await post<ServiceDetails>('/api/services', { kind, key: key.trim(), url: own ? url.trim() || offer.url : '' })
    notify(seesPictures ? `${name} is ready. ${model} sees the screenshots.` : `${name} is ready. ${TEXT_ONLY}`)
    location.replace(HERE)
  }
  return (
    <Page title={nameOf(offer)} back={`${HERE}/new`}>
      <Group footer={`It gets screenshots of the computer while Rawmote waits for a job.${kind === 'other' ? ' Ollama needs no key.' : ''}`}>
        {offer.keyPage && <Row kind="action" title="Get a Key" icon="open" to={offer.keyPage} />}
        {own && (
          <Row title="Address">
            <input aria-label="Address" type="url" value={url} placeholder={offer.url || 'http://192.168.1.20:11434'} autoComplete="off" onChange={(event) => setUrl(event.target.value)} />
          </Row>
        )}
        <Row title="Key">
          <input aria-label="Key" type="password" value={key} placeholder={kind === 'other' ? 'Optional' : 'Paste it here'} autoComplete="off" onChange={(event) => setKey(event.target.value)} />
        </Row>
      </Group>
      <div className="buttons">
        <Button kind="main" disabled={kind === 'other' ? !url.trim() : !key.trim()} onPress={add}>Add</Button>
      </div>
    </Page>
  )
}

export function ServiceSettings({ service: { id, name, kind } }: { service: Service }) {
  const notify = useNotify()
  const ask = useConfirm()
  const { run } = useAction()
  const [saved, setSaved] = useState<ServiceDetails>()
  const [url, setUrl] = useState('')
  const [key, setKey] = useState('')
  const [model, setModel] = useState('')
  const path = `/api/services/${id}`

  const show = (details: ServiceDetails) => {
    setSaved(details)
    setUrl(details.url)
    setKey('')
    setModel(details.model)
  }
  useEffect(() => void run(async () => show(await call('GET', path))), [])

  const save = async () => {
    show(await call('PATCH', path, { url, model, key: key.trim() || null }))
    notify(`${name} works.`)
  }
  const remove = async () => {
    if (!(await ask({ title: `Remove ${name}?`, text: 'Its key is deleted here. It stays valid at the service.', action: 'Remove' }))) return
    void run(async () => {
      await call('DELETE', path)
      location.replace(HERE)
    })
  }
  return (
    <Page title={name} back={HERE}>
      {saved && (
        <>
          <Group footer={saved.seesPictures === null ? undefined : saved.seesPictures ? 'This model sees the screenshots.' : TEXT_ONLY}>
            {isOwn(kind) && (
              <Row title="Address">
                <input aria-label="Address" type="url" value={url} autoComplete="off" onChange={(event) => setUrl(event.target.value)} />
              </Row>
            )}
            <Row title="Key">
              <input aria-label="Key" type="password" value={key} placeholder={saved.hasKey ? 'Saved' : 'None'} autoComplete="off" onChange={(event) => setKey(event.target.value)} />
            </Row>
            <Row title="Model" icon="choose">
              <select aria-label="Model" value={model} onChange={(event) => setModel(event.target.value)}>
                {[...new Set([saved.model, ...saved.models])].map((option) => (
                  <option key={option}>{option}</option>
                ))}
              </select>
            </Row>
          </Group>
          <div className="buttons">
            <Button kind="main" disabled={!url.trim()} onPress={save}>Save and Test</Button>
          </div>
          <Group>
            <Row kind="danger" title="Remove Service" onPress={() => void remove()} />
          </Group>
        </>
      )}
    </Page>
  )
}
