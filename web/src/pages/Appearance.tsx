import { Icon } from '../icons'
import { changeLook, THEMES, TINTS, useLook } from '../look'
import { Group, Page, Segments } from '../ui'
import { Laptop } from './Laptop'

export function Appearance() {
  const { theme, tint } = useLook()
  return (
    <Page title="Appearance" back="#/settings">
      <Laptop />
      <Group>
        <div className="cell-text">
          <Segments label="Appearance" value={theme} options={THEMES} onChange={(theme) => changeLook({ theme })} />
        </div>
      </Group>
      <Group title="Colour">
        <div className="cell-text swatches" role="radiogroup" aria-label="Colour">
          {TINTS.map((name) => (
            <label key={name} data-tint={name}>
              <input type="radio" name="tint" aria-label={name} checked={name === tint} onChange={() => changeLook({ tint: name })} />
              <Icon name="check" size={18} />
            </label>
          ))}
        </div>
      </Group>
    </Page>
  )
}
