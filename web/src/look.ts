/** How the app looks on this phone: light or dark, and in which colour. */
import { useSyncExternalStore } from 'react'

export const THEMES = [['system', 'Automatic'], ['light', 'Light'], ['dark', 'Dark']] as const
export const TINTS = ['blue', 'purple', 'pink', 'red', 'orange', 'yellow', 'green', 'graphite'] as const

export interface Look {
  theme: (typeof THEMES)[number][0]
  tint: (typeof TINTS)[number]
}

const KEPT = 'rawmote.look'
/** The colour around the page, such as behind the clock of the phone. The same as --ground in the styles. */
const GROUND = { light: '#f2f2f7', dark: '#000000' }
const listeners = new Set<() => void>()

let look: Look = { theme: 'system', tint: 'blue' }
try {
  look = { ...look, ...JSON.parse(localStorage.getItem(KEPT) ?? '{}') }
} catch {
  // Unreadable: the look it comes with will do.
}

export function applyLook() {
  const { theme, tint } = look
  Object.assign(document.documentElement.dataset, { theme, tint })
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
  const colours = ['--tint', '--on-tint'].flatMap((name) =>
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
