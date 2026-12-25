/** How the app looks on this phone: light or dark, the colour of everything that has power, and the typeface. */
import { useSyncExternalStore } from 'react'

export const THEMES = [['system', 'Automatic'], ['light', 'Light'], ['dark', 'Dark']] as const
export const COLOURS = ['yellow', 'orange', 'red', 'pink', 'purple', 'blue', 'green', 'grey'] as const
export const FONTS = [
  ['b612', 'B612'],
  ['system', 'System'],
  ['inter', 'Inter'],
  ['atkinson', 'Atkinson'],
  ['plex', 'IBM Plex Sans'],
  ['nunito', 'Nunito'],
  ['bitter', 'Bitter'],
  ['jetbrains', 'JetBrains Mono'],
] as const

export interface Look {
  theme: (typeof THEMES)[number][0]
  colour: (typeof COLOURS)[number]
  font: (typeof FONTS)[number][0]
}

const KEPT = 'rawmote.look'
/** The colour around the page, such as behind the clock of the phone. The same as --ground in the styles. */
const GROUND = { light: '#dde3e6', dark: '#0f1518' }
const listeners = new Set<() => void>()

let look: Look = { theme: 'system', colour: 'yellow', font: 'b612' }
try {
  look = { ...look, ...JSON.parse(localStorage.getItem(KEPT) ?? '{}') }
} catch {
  // Unreadable: the look it comes with will do.
}

export function applyLook() {
  const { theme, colour, font } = look
  Object.assign(document.documentElement.dataset, { theme, colour, font })
  for (const scheme of ['light', 'dark'] as const)
    document.querySelector(`meta[name=theme-color][media*=${scheme}]`)?.setAttribute('content', GROUND[theme === 'system' ? scheme : theme])
}

export function changeLook(part: Partial<Look>) {
  look = { ...look, ...part }
  localStorage.setItem(KEPT, JSON.stringify(look))
  applyLook()
  listeners.forEach((listener) => listener())
}

/** The colour of a lit button and of the icon on it, each on light and on dark ground, for what cannot read our styles. */
export function buttonColours(): string[] {
  const probe = document.body.appendChild(document.createElement('i'))
  const colours = ['--lamp', '--on-lamp'].flatMap((name) =>
    ['light', 'dark'].map((scheme) => {
      probe.style.cssText = `color-scheme: ${scheme}; color: var(${name})`
      const parts = getComputedStyle(probe).color.match(/\d+/g) ?? []
      return parts.slice(0, 3).map((part) => Number(part).toString(16).padStart(2, '0')).join('')
    }),
  )
  probe.remove()
  return colours
}

export const useLook = () =>
  useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    () => look,
  )
