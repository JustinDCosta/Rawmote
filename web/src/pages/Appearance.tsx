import { changeLook, COLOURS, FONTS, THEMES, useLook } from '../look'
import { clock } from '../time'
import { Choice, Page } from '../ui'
import { Case, Words } from './Laptop'

export function Appearance() {
  const { theme, colour, font } = useLook()
  return (
    <Page title="Appearance" back="#/settings">
      <div aria-hidden="true">
        <Case lit light="on">
          <Words big="On" small={`since ${clock(Date.now() / 1000)}`} />
        </Case>
      </div>
      <Choice label="Theme" value={theme} options={THEMES} onChange={(theme) => changeLook({ theme })} />
      <Choice
        label="Colour"
        value={colour}
        options={COLOURS.map((name) => [name, <i className="dot" data-colour={name} role="img" aria-label={name} />])}
        onChange={(colour) => changeLook({ colour })}
      />
      <Choice
        label="Font"
        value={font}
        options={FONTS.map(([name, label]) => [name, <span data-font={name}>{label}</span>])}
        onChange={(font) => changeLook({ font })}
      />
    </Page>
  )
}
