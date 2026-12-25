import type { Snapshot } from '../types'
import { Row } from '../ui'

/** What the main screen shows until there is a computer. */
export function FirstSteps({ state }: { state: Snapshot }) {
  return (
    <section className="first-steps">
      <h2>Nothing to control yet</h2>
      <p>Two things to add. Either works without the other.</p>
      <Row icon="laptop" title="Add your computer" note="Turn it on and off, unlock it, watch what it is doing" to="#/settings/computer" />
      {state.plugs.length === 0 && <Row icon="plug" title="Add a plug" note="Any plug that works in the Smart Life app" to="#/settings/plug" />}
    </section>
  )
}
