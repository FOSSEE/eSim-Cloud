/* eslint-env jest */
import { collectPhases, phaseCurves, unwrapPhase } from '../phase'

test('jumps at 180 degrees are removed, other changes are kept', () => {
  expect(unwrapPhase([170, 179, -179, -170])).toEqual([170, 179, 181, 190])
  expect(unwrapPhase([-179, 179, -179])).toEqual([-179, -181, -179])
  expect(unwrapPhase([180, -180, 180, -180])).toEqual([180, 180, 180, 180])
  expect(unwrapPhase([0, -45, -90])).toEqual([0, -45, -90])
  expect(unwrapPhase([-170, 170, 10, -170, 170])).toEqual([-170, -190, -350, -530, -550])
  expect(unwrapPhase([])).toEqual([])
})

test('phases line up with the signals of all tables', () => {
  const phases = collectPhases([
    { y: [['1'], ['2']], phase: [null, ['-4.5e+01']] },
    { y: [['3']] },
    { y: [['4']], phase: [['90']] }
  ])
  expect(phases).toEqual([null, [-45], null, [90]])
})

test('curves leave out the repeated x axis and signals without a phase', () => {
  const curves = phaseCurves(['frequency', 'frequency', 'n1', 'n2'],
    [[0], null, [-45]], { 1: 'red', 2: 'green', 3: 'blue' })
  expect(curves).toEqual({
    labels: ['frequency', 'phase(n2)'], y: [[-45]], probeColors: { 1: 'blue' }
  })
})

test('results without a phase give no graph', () => {
  expect(phaseCurves(['time', 'n1'], [null])).toBeNull()
  expect(phaseCurves(['time', 'n1'], undefined)).toBeNull()
})
