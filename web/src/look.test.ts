import { expect, test } from 'vitest'
import { COLOURS, FONTS } from './look'
import styles from './styles.css?raw'

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5]
    .map((start) => parseInt(hex.slice(start, start + 2), 16) / 255)
    .map((part) => (part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4)) as [number, number, number]
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function contrast(one: string, other: string): number {
  const [low, high] = [luminance(one), luminance(other)].sort((a, b) => a - b) as [number, number]
  return (high + 0.05) / (low + 0.05)
}

test.each(COLOURS)('what is written on a %s lamp can be read', (colour) => {
  const [, light, dark] = styles.match(new RegExp(`\\[data-colour='${colour}'\\] \\{\\s*--lamp: light-dark\\((#\\w{6}), (#\\w{6})\\)`)) ?? []
  const writing = styles.match(/--on-lamp: (#\w{6})/)![1]!
  for (const lamp of [light, dark]) expect(contrast(lamp!, writing)).toBeGreaterThanOrEqual(6)
})

test.each(FONTS)('the font %s has its files', (font) => {
  const face = styles.match(new RegExp(`\\[data-font='${font}'\\] \\{\\s*--face: ([^;]+);`))?.[1]
  if (font === 'system') expect(face).toBe('system-ui')
  else expect(styles).toContain(`@font-face {\n  font-family: ${face};`)
})
