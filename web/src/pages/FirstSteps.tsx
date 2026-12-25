import type { Snapshot } from '../types'
import { Group, Row } from '../ui'

/** What the main screen offers until there is a computer. */
export function FirstSteps({ state }: { state: Snapshot }) {
  return (
    <Group footer="Either one works without the other.">
      <Row icon="laptop" colour="#8e8e93" title="Add Computer" note="Turn it on and off from afar" to="#/settings/computer" />
      {state.plugs.length === 0 && <Row icon="plug" colour="#ff9500" title="Add Plug" note="Any that works with Smart Life" to="#/settings/plug" />}
    </Group>
  )
}
