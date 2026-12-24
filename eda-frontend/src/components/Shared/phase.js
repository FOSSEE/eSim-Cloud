/**
 * AC results hold the magnitude in `y` and, per signal, the phase in degrees
 * in `phase`. A signal without a phase has null there.
 */

/** ngspice phases stop at +-180. Remove the jumps, so that a curve goes on. */
export function unwrapPhase (degrees) {
  let turns = 0
  return degrees.map((value, i) => {
    if (i > 0) turns -= Math.round((value - degrees[i - 1]) / 360)
    return value + turns * 360
  })
}

/** Phases of all signals of a result, in the order of the merged `y` lists. */
export function collectPhases (tables) {
  return [].concat(...tables.map(({ y, phase }) => y.map((_, i) =>
    phase && phase[i] ? unwrapPhase(phase[i].map(parseFloat)) : null)))
}

/** Labels, curves and colors for a phase graph, or null without any phase. */
export function phaseCurves (labels, phases, probeColors) {
  const curves = { labels: [labels[0]], y: [], probeColors: {} }
  ;(phases || []).forEach((values, i) => {
    // ngspice may repeat the x axis as a signal
    if (!values || labels[i + 1] === labels[0]) return
    curves.labels.push(`phase(${labels[i + 1]})`)
    curves.y.push(values)
    if (probeColors && probeColors[i + 1]) {
      curves.probeColors[curves.y.length] = probeColors[i + 1]
    }
  })
  return curves.y.length > 0 ? curves : null
}
