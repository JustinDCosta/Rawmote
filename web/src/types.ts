/** What the server sends whenever something changes. Times are in seconds since 1970. */
export interface Snapshot {
  version: string
  computers: Computer[]
  plugs: Plug[]
  /** Model services, in the order they get asked. */
  services: Service[]
}

export interface Computer {
  id: string
  name: string
  state: 'on' | 'locked' | 'signin' | 'asleep' | 'off' | 'lost'
  since: number
  battery: Battery | null
  plugId: string | null
  /** Whether the plug goes off once this computer is down. */
  cutPlug: boolean
  /** Whether it goes on and off with its plug, whoever switches that. */
  followPlug: boolean
  /** Whether it may be shut down from afar while it is locked. */
  forceLocked: boolean
  os: string | null
  version: string | null
  power: { sleep: 'standby' | 'hibernate' | 'none'; wake: boolean; fastStartup: boolean } | null
  unlock: boolean | null
  macs: string[]
  job: Job | null
  watch: Watch | null
}

export interface Battery {
  percent: number
  charging: boolean
}

/** A computer on its way up or down. With an error, it did not get there. */
export interface Job {
  kind: 'up' | 'down'
  action?: DownAction
  step: 'plug' | 'signal' | 'asking' | 'leaving' | 'returning'
  startedAt: number
  /** When the plug is going to be cut. */
  until?: number
  error: string | null
  note: string | null
  canForce?: boolean
}

export type DownAction = 'sleep' | 'shutdown' | 'restart'

export interface Watch {
  id: string
  goal: string
  everyMinutes: number
  thenDo: 'sleep' | 'shutdown'
  cutPlug: boolean
  status: 'watching' | 'second_look' | 'leaving' | 'powering_down'
  startedAt: number
  nextCheckAt: number | null
  downAt: number | null
  checks: Check[]
}

export interface Check {
  id: number
  at: number
  verdict: 'finished' | 'working' | 'stuck' | 'unseen' | 'gone' | 'blind' | 'no_answer'
  seen: string
  method: 'picture' | 'text' | null
  shots: string[]
}

export interface Plug {
  id: string
  name: string
  online: boolean | null
  on: boolean | null
  watts: number | null
}

export interface Service {
  id: string
  kind: string
  name: string
  model: string
  seesPictures: boolean | null
}

export interface ServiceDetails extends Service {
  url: string
  models: string[]
  hasKey: boolean
}

/** A kind of service that can be added. */
export interface Offer {
  kind: string
  name: string
  note: string
  keyPage: string
  url: string
}

export interface Phone {
  id: string
  label: string
  createdAt: number
  usedAt: number | null
  isThis: boolean
}

export interface Activity {
  id: number
  at: number
  kind: string
  text: string
}
