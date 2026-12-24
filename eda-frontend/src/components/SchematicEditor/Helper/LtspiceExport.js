/**
 * LtspiceExport.js — convert the SVG canvas document to an LTspice .asc file.
 *
 * The export is schematic-level, not pin-exact: LTspice symbols have their
 * own pin geometry, so components and wires are placed at scaled canvas
 * coordinates. Power/ground symbols become FLAG net labels at their pin so
 * the wire they sit on keeps its net name.
 */

import { pinAbsolutePosition } from '../Canvas/geometry'
import { powerNetName } from '../Canvas/dsuNetlist'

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

function flagNetName (name) {
  if (name === 'GND') return '0'
  // Escape whitespace without colliding with underscores or literal escapes.
  if (name === '0') return '%30'
  return name.replace(/[%\s]/g, encodeURIComponent)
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
    const rail = powerNetName(comp)
    if (!rail) continue
    const pin = (comp.pins && comp.pins[0]) ? pinAbsolutePosition(comp, comp.pins[0]) : { x: comp.x, y: comp.y }
    output.push(`FLAG ${toAscCoord(pin.x)} ${toAscCoord(pin.y)} ${flagNetName(rail)}`)
  }

  let sequence = 1
  for (const comp of components) {
    if (comp.symbol === 'FLG' || powerNetName(comp) !== null) continue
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
