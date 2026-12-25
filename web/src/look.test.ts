import { expect, test } from 'vitest'
import { TINTS } from './look'
import styles from './styles.css?raw'

type Pair = [light: string, dark: string]

function luminance(colour: string): number {
  const hex = colour.length === 4 ? colour.replace(/\w/g, '$&$&') : colour
  const [r, g, b] = [1, 3, 5]
    .map((start) => parseInt(hex.slice(start, start + 2), 16) / 255)
    .map((part) => (part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4)) as [number, number, number]
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function contrast(one: string, other: string): number {
  const [low, high] = [luminance(one), luminance(other)].sort((a, b) => a - b) as [number, number]
  return (high + 0.05) / (low + 0.05)
}

function token(tint: string, name: string): Pair {
  const rule = styles.match(new RegExp(`\\[data-tint='${tint}'\\] \\{([^}]*)`))?.[1] ?? ''
  const value = rule.match(new RegExp(`--${name}: ([^;]*)`))?.[1] ?? '#ffffff' // white is what --on-tint starts out as
  const [light, dark] = value.match(/#\w+/g) as [string, string?]
  return [light, dark ?? light]
}

test.each(TINTS)('everything stays readable in %s', (tint) => {
  const button = token(tint, 'tint')
  const label = token(tint, 'on-tint')
  const ink = token(tint, 'ink')
  const grounds: Pair[] = [['#ffffff', '#1c1c1e'], ['#f2f2f7', '#2c2c2e']]
  for (const scheme of [0, 1] as const) {
    expect(contrast(label[scheme], button[scheme])).toBeGreaterThanOrEqual(4.5)
    for (const ground of grounds) expect(contrast(ink[scheme], ground[scheme])).toBeGreaterThanOrEqual(4.5)
  }
})
