/**
 * LtspiceExport.js — convert the SVG canvas document to an LTspice .asc file.
 *
 * The export is schematic-level, not pin-exact: LTspice symbols have their
 * own pin geometry, so components and wires are placed at scaled canvas
 * coordinates. Power/ground symbols become FLAG net labels at their pin so
 * the wire they sit on keeps its net name.
 */

import { pinAbsolutePosition } from '../Canvas/geometry'

// eSim component name -> LTspice symbol
const LTSPICE_SYMBOL_MAP = {
  Resistor: 'res',
  Capacitor: 'cap',
  Inductor: 'ind',
  VoltageSource: 'voltage',
  Vdc: 'voltage',
  Vac: 'voltage',
  Vsource: 'voltage',
  CurrentSource: 'current',
  Idc: 'current',
  Diode: 'diode',
  NPN: 'npn',
  PNP: 'pnp',
  NMOS: 'nmos',
  PMOS: 'pmos',
  OpAmp: 'OpAmps\\\\opamp'
}

// eSim reference prefix -> LTspice symbol, used when the name is not mapped
const LTSPICE_PREFIX_MAP = {
  R: 'res',
  C: 'cap',
  L: 'ind',
  V: 'voltage',
  I: 'current',
  D: 'diode'
}

const POWER_SYMBOLS = ['PWR', 'GND']

export function ltspiceSymbolFor (comp) {
  if (LTSPICE_SYMBOL_MAP[comp.name] !== undefined) return LTSPICE_SYMBOL_MAP[comp.name]
  const upperName = (comp.name || '').toUpperCase()
  const prefix = (comp.symbol || '').charAt(0).toUpperCase()
  if (prefix === 'Q') return upperName.includes('PNP') ? 'pnp' : 'npn'
  if (prefix === 'M') return upperName.includes('PMOS') || upperName.includes('_P') ? 'pmos' : 'nmos'
  return LTSPICE_PREFIX_MAP[prefix] || 'res'
}

// LTspice works on a 16-unit grid; the canvas uses an 8-unit grid
const toAscCoord = (v) => Math.round((v || 0) / 8) * 16

// GND -> node 0; any other supply (VCC, +5V, ...) keeps its name as the net
function flagNetName (comp) {
  const name = (comp.name || '').toUpperCase()
  if (!name || name === 'GND' || name === 'GNDA' || name === 'GNDD' || name === 'EARTH') return '0'
  return comp.name.replace(/\s+/g, '_')
}

/**
 * @param {Object} doc  schematicStore document: { components, wires }
 * @returns {string} LTspice .asc file contents
 */
export function generateLTspiceAsc (doc) {
  const output = ['Version 4', 'SHEET 1 880 680']

  const components = (doc && doc.components) || []
  const wires = (doc && doc.wires) || []

  // Wires first, as LTspice writes them: one WIRE per polyline segment
  for (const wire of wires) {
    const pts = wire.points || []
    for (let i = 1; i < pts.length; i++) {
      output.push(`WIRE ${toAscCoord(pts[i - 1].x)} ${toAscCoord(pts[i - 1].y)} ${toAscCoord(pts[i].x)} ${toAscCoord(pts[i].y)}`)
    }
  }

  for (const comp of components) {
    // KiCad PWR_FLAG (FLG) is an ERC marker only and is not exported
    if (!POWER_SYMBOLS.includes(comp.symbol)) continue
    const pin = (comp.pins && comp.pins[0]) ? pinAbsolutePosition(comp, comp.pins[0]) : { x: comp.x, y: comp.y }
    output.push(`FLAG ${toAscCoord(pin.x)} ${toAscCoord(pin.y)} ${flagNetName(comp)}`)
  }

  let sequence = 1
  for (const comp of components) {
    if (comp.symbol === 'FLG' || POWER_SYMBOLS.includes(comp.symbol)) continue
    const props = comp.properties || {}
    const rotation = ((Math.round((comp.rotation || 0) / 90) * 90) % 360 + 360) % 360
    output.push(`SYMBOL ${ltspiceSymbolFor(comp)} ${toAscCoord(comp.x)} ${toAscCoord(comp.y)} R${rotation}`)
    output.push(`SYMATTR InstName ${props.PREFIX || ((comp.symbol || 'X').charAt(0).toUpperCase() + sequence)}`)
    if (props.VALUE !== undefined && props.VALUE !== '') {
      output.push(`SYMATTR Value ${props.VALUE}`)
    }
    sequence++
  }

  return output.join('\n')
}
