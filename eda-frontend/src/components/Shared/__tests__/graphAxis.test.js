/* eslint-env jest */
import { hasLinearAxis } from '../graphAxis'

test('time and single DC sweeps are drawn to scale', () => {
  expect(hasLinearAxis('time', [0, 1e-9, 1e-9, 1e-3])).toBe(true)
  expect(hasLinearAxis('v-sweep', [5, 3, 1])).toBe(true)
})

test('other results keep even spacing', () => {
  expect(hasLinearAxis('frequency', [1, 10, 100])).toBe(false)
  expect(hasLinearAxis('v-sweep', [0, 1, 2, 0, 1, 2])).toBe(false)
  expect(hasLinearAxis('time', [1])).toBe(false)
  expect(hasLinearAxis('time', [])).toBe(false)
  expect(hasLinearAxis('time', [0, NaN, 1])).toBe(false)
})
