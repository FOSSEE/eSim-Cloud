/* eslint-env jest */
/**
 * Canvas power nets, netlist preview, component labels and LTspice export.
 */

import React from 'react'
import { Provider } from 'react-redux'
import { fireEvent, render } from '@testing-library/react'
import store from '../../../../redux/store'
import NetlistPreviewPanel from '../../NetlistPreviewPanel'
import { ErcCheck, GenerateNetList } from '../ToolbarTools'
import { buildComponentCanvasLabel, buildNetlistFromGraph, checkNetlistErc } from '../NetlistExporter'
import { generateLTspiceAsc, ltspiceSymbolFor } from '../LtspiceExport'
import { buildNetwork, checkErc, compileNetlist } from '../../Canvas/dsuNetlist'
import { schematicStore } from '../../Canvas/schematicStore'

jest.mock('react-ace', () => props => props.value)
jest.mock('brace/theme/monokai', () => ({}))
jest.mock('brace/theme/github', () => ({}))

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

const rail = (id, name, x) => comp({
  id, name, x, y: 0, symbol: 'PWR', properties: {}, pins: [{ number: '1', dx: 0, dy: 0 }]
})
const wire = (id, x) => ({ id, points: [{ x, y: 0 }, { x, y: 50 }] })

describe('power nets', () => {
  const floating = {
    components: [comp({}), rail('a', 'VCC', 80), rail('b', 'VSS', 140)],
    wires: [wire('a', 80), wire('b', 140)]
  }

  test('separate VCC wires share one source node and only GND is 0', () => {
    const doc = {
      components: [
        comp({ id: 'v', symbol: 'V', name: 'DC', properties: { NAME: 'DC', VALUE: '5' } }),
        comp({ id: 'r', x: 240 }),
        rail('a', 'VCC', 80), rail('b', 'GND-RESCUE-Sheet', 140),
        { ...rail('c', '', 240), properties: { NAME: 'vcc-RESCUE-Other' } },
        { ...rail('d', undefined, 300), properties: { NAME: 'GND' } }
      ],
      wires: [wire('va', 80), wire('ga', 140), wire('vb', 240), wire('gb', 300)]
    }
    const { main, wireNode, network } = compileNetlist(doc)
    expect(main.trim().split(/\s+/)).toEqual(['V1', 'N1', '0', 'DC', '5', 'R1', 'N1', '0', '1k'])
    expect([...wireNode.values()]).toEqual(['N1', '0', 'N1', '0'])
    expect(network.nodeOf(240, 0)).toBe('N1')
    expect(checkErc(doc)).toMatchObject({ isValid: true, ground: 2 })
    expect(generateLTspiceAsc(doc).match(/FLAG .*$/gm)).toEqual([
      'FLAG 160 0 VCC', 'FLAG 288 0 0', 'FLAG 480 0 VCC', 'FLAG 608 0 0'
    ])
  })

  test('distinct rail names survive both SPICE and LTspice export', () => {
    const doc = {
      components: [comp({}), rail('a', 'V A', 80), rail('b', 'V_A', 140)],
      wires: [wire('a', 80), wire('b', 140)]
    }
    expect(compileNetlist(doc).main.trim()).toBe('R1 N1 N2 1k')
    expect(generateLTspiceAsc(doc).match(/FLAG .*$/gm)).toEqual(['FLAG 160 0 V%20A', 'FLAG 288 0 V_A'])
  })

  test('supply-only wires have labels without taking device numbers or plot entries', () => {
    const doc = {
      components: [rail('a', 'VCC', 0), rail('b', 'VCC', 40), rail('c', 'GND', 200), comp({})],
      wires: [wire('a', 0), wire('b', 40), wire('c', 200)]
    }
    const { nodeList, wireNode, pinNode } = buildNetwork(doc)
    expect([...nodeList]).toEqual(['N1', 'N2'])
    expect([...pinNode.values()]).toEqual(['N1', 'N2'])
    expect(wireNode.get('a')).toBe('N3')
    expect(wireNode.get('b')).toBe('N3')
    expect(wireNode.get('c')).toBe('0')
  })

  test('a GND on an unrelated stub does not ground the device', () => {
    const doc = {
      components: [...floating.components, { ...rail('g', '', 200), symbol: 'GND' }],
      wires: [...floating.wires, wire('g', 200)]
    }
    expect(checkErc(doc)).toMatchObject({ ground: 1, pinNC: 0, isValid: false, errorMsg: 'Ground not connected' })
  })

  test('fully wired supplies without GND fail ERC and netlisting', () => {
    schematicStore.loadDocument(floating)
    expect(checkNetlistErc()).toMatchObject({ ground: 0, pinNC: 0, isValid: false, errorMsg: 'Ground not connected' })
    expect(compileNetlist(floating).errorMsg).toBe('Ground not connected')
    expect(buildNetlistFromGraph().errorMsg).toBe('Ground not connected')
    const alert = jest.spyOn(window, 'alert').mockImplementation(() => {})
    ErcCheck()
    expect(GenerateNetList()).toBeUndefined()
    expect(alert.mock.calls).toEqual([['Ground not connected'], ['Ground not connected']])
    alert.mockRestore()
  })

  test('preview refresh reports missing GND and cannot send the error to the simulator', async () => {
    schematicStore.loadDocument(floating)
    const { getByText, findByText } = render(
      <Provider store={store}>
        <NetlistPreviewPanel gridRef={{ current: { graph: schematicStore } }} />
      </Provider>
    )
    fireEvent.click(getByText('Netlist Preview'))
    fireEvent.click(getByText('Refresh'))
    expect(await findByText('// Error: Ground not connected')).toBeInTheDocument()
    expect(getByText('Send to Simulator').closest('button')).toBeDisabled()
  })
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
