/* eslint-env jest */
import { prefixFor, withPrefix } from '../units'

test('prefix follows the largest magnitude', () => {
  const cases = [
    [[0, 5], 'si'], [[-0.0382, 0], 'm'], [[4.999999, 5.000001], 'si'],
    [[2.5e-6], 'u'], [[1e-3], 'm'], [[999], 'si'], [[-1200, 3], 'K'],
    [[3e-13], 'p'], [[0, 0], 'si'], [[1e-18], 'si'], [[], 'si'],
    [[NaN, 2e6], 'M'], [[7e12], 'G']
  ]
  for (const [values, prefix] of cases) expect(prefixFor(values)).toBe(prefix)
})

test('values are shown with their prefix', () => {
  expect(withPrefix(-0.0382433, 'm', 2)).toBe('-38.24 m')
  expect(withPrefix(5, 'si', 3)).toBe('5.000')
  expect(withPrefix(1500, 'K', 1)).toBe('1.5 K')
})
