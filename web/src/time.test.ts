import { expect, test } from 'vitest'
import { countdown, day, longDay, moment } from './time'

const at = (text: string) => new Date(text).getTime() / 1000
const now = at('2026-03-11T14:30:00') // a Wednesday

test('moments get shorter the closer they are', () => {
  expect(moment(at('2026-03-11T09:05:00'), now)).toMatch(/^0?9:05/)
  expect(moment(at('2026-03-10T23:59:00'), now)).toMatch(/^yesterday /)
  expect(moment(at('2026-03-08T08:00:00'), now)).toMatch(/^Sunday /)
  expect(moment(at('2026-02-01T08:00:00'), now)).toBe('1 February')
})

test('days follow the calendar, not 24 hour steps', () => {
  expect(day(at('2026-03-11T00:01:00'), now)).toBe('Today')
  expect(day(at('2026-03-10T23:59:00'), at('2026-03-11T00:01:00'))).toBe('Yesterday')
  // The night the clocks change is an hour short.
  expect(day(at('2026-03-28T12:00:00'), at('2026-03-29T12:00:00'))).toBe('Yesterday')
})

test('the lock screen names the whole day', () => {
  expect(longDay(now)).toMatch(/^Wednesday,? 11 March$/)
})

test('countdowns stop at zero', () => {
  expect(countdown(now + 102, now)).toBe('1:42')
  expect(countdown(now + 5, now)).toBe('0:05')
  expect(countdown(now - 5, now)).toBe('0:00')
})
