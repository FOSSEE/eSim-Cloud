/* eslint-env jest */
/**
 * Tests for the upstream features ported onto the SVG canvas:
 * component value labels (buildComponentCanvasLabel) and LTspice export.
 */

import { buildComponentCanvasLabel } from '../NetlistExporter'
import { generateLTspiceAsc, ltspiceSymbolFor } from '../LtspiceExport'

const comp = (over) => ({
  id: '1',
  name: 'R',
  symbol: 'R',
  x: 80,
  y: 40,
  width: 60,
  height: 20,
  rotation: 0,
  properties: { PREFIX: 'R1', VALUE: '1k' },
  pins: [
    { number: '1', dx: 0, dy: 10 },
    { number: '2', dx: 60, dy: 10 }
  ],
  ...over
})

describe('buildComponentCanvasLabel', () => {
  test('passives show their value on a second line', () => {
    expect(buildComponentCanvasLabel('R1', { PREFIX: 'R1', VALUE: '1k' })).toBe('R1\n1k')
    expect(buildComponentCanvasLabel('C3', { PREFIX: 'C3', VALUE: '10u' })).toBe('C3\n10u')
  })

  test('missing value does not render "undefined"', () => {
    expect(buildComponentCanvasLabel('R1', { PREFIX: 'R1' })).toBe('R1')
    expect(buildComponentCanvasLabel('L1', { PREFIX: 'L1' })).toBe('L1')
  })

  test('transistors and MOSFETs hide the value', () => {
    expect(buildComponentCanvasLabel('Q1', { PREFIX: 'Q1', VALUE: 'BC547' })).toBe('Q1')
    expect(buildComponentCanvasLabel('M1', { PREFIX: 'M1', VALUE: 'nmos' })).toBe('M1')
  })

  test('SINE/PULSE/EXP sources hide the value, DC sources show it', () => {
    expect(buildComponentCanvasLabel('V1', { PREFIX: 'V1', NAME: 'SINE', VALUE: '5' })).toBe('V1')
    expect(buildComponentCanvasLabel('V2', { PREFIX: 'V2', NAME: 'DC', VALUE: '5' })).toBe('V2\n5')
  })

  test('extra expression is appended', () => {
    expect(buildComponentCanvasLabel('R1', { PREFIX: 'R1', VALUE: '1k', EXTRA_EXPRESSION: 'tc=0.1' }))
      .toBe('R1\n1k tc=0.1')
  })
})

describe('ltspiceSymbolFor', () => {
  test('maps eSim prefixes to LTspice symbols', () => {
    expect(ltspiceSymbolFor({ name: 'R', symbol: 'R' })).toBe('res')
    expect(ltspiceSymbolFor({ name: 'C', symbol: 'C' })).toBe('cap')
    expect(ltspiceSymbolFor({ name: 'DC', symbol: 'V' })).toBe('voltage')
    expect(ltspiceSymbolFor({ name: 'Q_PNP_BCE', symbol: 'Q' })).toBe('pnp')
    expect(ltspiceSymbolFor({ name: 'Q_NPN_BCE', symbol: 'Q' })).toBe('npn')
    expect(ltspiceSymbolFor({ name: 'Diode', symbol: 'D' })).toBe('diode')
  })
})

describe('generateLTspiceAsc', () => {
  test('empty document yields only the header', () => {
    expect(generateLTspiceAsc({ components: [], wires: [] })).toBe('Version 4\nSHEET 1 880 680')
    expect(generateLTspiceAsc(undefined)).toBe('Version 4\nSHEET 1 880 680')
  })

  test('emits SYMBOL/SYMATTR, FLAGs and one WIRE per segment', () => {
    const doc = {
      components: [
        comp({}),
        comp({ id: '2', name: 'DC', symbol: 'V', rotation: 90, properties: { PREFIX: 'V1', VALUE: '5' } }),
        comp({ id: '3', name: 'GND', symbol: 'PWR', x: 0, y: 0, width: 20, height: 20, properties: {}, pins: [{ number: '1', dx: 10, dy: 0 }] }),
        comp({ id: '4', name: 'VCC', symbol: 'PWR', x: 40, y: 0, width: 20, height: 20, properties: {}, pins: [{ number: '1', dx: 10, dy: 0 }] }),
        comp({ id: '5', name: 'PWR_FLAG', symbol: 'FLG', properties: {} })
      ],
      wires: [{ id: 'w1', points: [{ x: 0, y: 0 }, { x: 80, y: 0 }, { x: 80, y: 40 }] }]
    }
    const lines = generateLTspiceAsc(doc).split('\n')
    expect(lines).toEqual([
      'Version 4',
      'SHEET 1 880 680',
      'WIRE 0 0 160 0',
      'WIRE 160 0 160 80',
      'FLAG 16 0 0',
      'FLAG 96 0 VCC',
      'SYMBOL res 160 80 R0',
      'SYMATTR InstName R1',
      'SYMATTR Value 1k',
      'SYMBOL voltage 160 80 R90',
      'SYMATTR InstName V1',
      'SYMATTR Value 5'
    ])
  })

  test('unannotated components get a sequential fallback name', () => {
    const asc = generateLTspiceAsc({ components: [comp({ properties: { VALUE: '' } })], wires: [] })
    expect(asc).toContain('SYMATTR InstName R1')
    expect(asc).not.toContain('SYMATTR Value')
  })
})
