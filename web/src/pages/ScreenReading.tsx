import { useEffect, useState } from 'react'
import { call, explain, post } from '../api'
import { Icon } from '../icons'
import type { Offer, Service, ServiceDetails } from '../types'
import { Field, Key, Page, Row, useAction, useNotify } from '../ui'

const HERE = '#/settings/reading'
const WHAT_FOR = 'While Rawmote waits for a job, a model looks at screenshots of the computer.'
const TEXT_ONLY =
  'Pictures do not reach this model. Rawmote reads the text on the screen itself and sends that, which is enough for most downloads and terminals but not for things without text.'

/** Services where the address is up to the owner. */
const isOwn = (kind: string) => kind === 'omnibridge' || kind === 'other'

export function ScreenReading({ services }: { services: Service[] }) {
  const { busy, run } = useAction()
  if (!services.length) return <AddService back="#/settings" />
  return (
    <Page title="Screen reading" back="#/settings">
      <p>{WHAT_FOR}</p>
      {services.length > 1 && (
        <Field label="Ask first" hint="If it does not answer, the others step in.">
          <select disabled={busy} value={services[0]!.id} onChange={(event) => void run(() => post(`/api/services/${event.target.value}/first`))}>
            {services.map(({ id, name }) => (
              <option key={id} value={id}>{name}</option>
            ))}
          </select>
        </Field>
      )}
      <section>
        <h2>Services</h2>
        {services.map(({ id, name, model, seesPictures }) => (
          <Row key={id} title={name} note={seesPictures === false ? `${model}, text only` : model} to={`${HERE}/${id}`} />
        ))}
        <Row title="Add a service" to={`${HERE}/new`} />
      </section>
    </Page>
  )
}

function useOffers() {
  const notify = useNotify()
  const [offers, setOffers] = useState<Offer[]>([])
  useEffect(() => void call<Offer[]>('GET', '/api/services/offers').then(setOffers, (error) => notify(explain(error))), [])
  return offers
}

const nameOf = (offer: Offer) => offer.name || 'Other address'

export function AddService({ back = HERE }: { back?: string }) {
  const offers = useOffers()
  return (
    <Page title={back === HERE ? 'Add a service' : 'Screen reading'} back={back}>
      <p>{WHAT_FOR} Choose who runs that model.</p>
      <section>
        {offers.map((offer) => (
          <Row key={offer.kind} title={nameOf(offer)} note={offer.note} to={`${HERE}/new/${offer.kind}`} />
        ))}
      </section>
    </Page>
  )
}

export function NewService({ kind }: { kind: string }) {
  const notify = useNotify()
  const offer = useOffers().find((entry) => entry.kind === kind)
  const [url, setUrl] = useState('')
  const [key, setKey] = useState('')
  if (!offer) return <Page title="Add a service" back={`${HERE}/new`}>{null}</Page>

  const own = isOwn(kind)
  const add = async () => {
    const { name, model, seesPictures } = await post<ServiceDetails>('/api/services', { kind, key: key.trim(), url: own ? url.trim() || offer.url : '' })
    notify(seesPictures ? `${name} is ready. ${model} sees the screenshots.` : `${name} is ready. ${TEXT_ONLY}`)
    location.replace(HERE)
  }
  return (
    <Page title={nameOf(offer)} back={`${HERE}/new`}>
      <p>It gets screenshots of the computer while Rawmote waits for a job.</p>
      {offer.keyPage && (
        <a className="key" href={offer.keyPage} target="_blank">
          <Icon name="open" /> Get a key
        </a>
      )}
      {own && (
        <Field label="Address">
          <input type="url" value={url} placeholder={offer.url || 'http://192.168.1.20:11434'} autoComplete="off" onChange={(event) => setUrl(event.target.value)} />
        </Field>
      )}
      <Field label="Key" hint={kind === 'other' ? 'Ollama needs none.' : undefined}>
        <input type="password" value={key} autoComplete="off" onChange={(event) => setKey(event.target.value)} />
      </Field>
      <Key kind="main" disabled={kind === 'other' ? !url.trim() : !key.trim()} onPress={add}>Add</Key>
    </Page>
  )
}

export function ServiceSettings({ service: { id, name, kind } }: { service: Service }) {
  const notify = useNotify()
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
    await call('DELETE', path)
    location.replace(HERE)
  }
  if (!saved) return <Page title={name} back={HERE}>{null}</Page>
  return (
    <Page title={name} back={HERE}>
      {isOwn(kind) && (
        <Field label="Address">
          <input type="url" value={url} autoComplete="off" onChange={(event) => setUrl(event.target.value)} />
        </Field>
      )}
      <Field label="Key" hint={saved.hasKey ? 'A key is saved. Leave this empty to keep it.' : undefined}>
        <input type="password" value={key} autoComplete="off" onChange={(event) => setKey(event.target.value)} />
      </Field>
      <Field label="Model">
        <select value={model} onChange={(event) => setModel(event.target.value)}>
          {[...new Set([saved.model, ...saved.models])].map((option) => (
            <option key={option}>{option}</option>
          ))}
        </select>
      </Field>
      {saved.seesPictures !== null && <p className="aside">{saved.seesPictures ? 'This model sees the screenshots.' : TEXT_ONLY}</p>}
      <Key kind="main" disabled={!url.trim()} onPress={save}>Save and test</Key>
      <section>
        <h2>Remove</h2>
        <p>Rawmote forgets this service and its key. The key stays valid at the service.</p>
        <Key confirm="Tap again to remove" onPress={remove}>Remove {name}</Key>
      </section>
    </Page>
  )
}
