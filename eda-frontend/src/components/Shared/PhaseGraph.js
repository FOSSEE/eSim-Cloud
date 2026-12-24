import React, { useMemo } from 'react'
import PropTypes from 'prop-types'
import Graph from './Graph'
import { phaseCurves } from './phase'

/** The phase half of a Bode plot. Draws nothing for results without a phase. */
export default function PhaseGraph ({ labels, x, phases, probeColors, xscale, precision }) {
  // Graph redraws when it gets new arrays, so keep them between renders
  const colorKey = JSON.stringify(probeColors)
  const curves = useMemo(() => phaseCurves(labels, phases, probeColors),
    [labels.join(), phases, colorKey])
  if (!curves) return null
  return (
    <div className="phase-graph" style={{ marginTop: '20px' }}>
      <div style={{ fontWeight: 'bold', fontSize: '13px', color: '#24292e', textAlign: 'left' }}>
        Phase (degrees)
      </div>
      <Graph
        labels={curves.labels}
        x={x}
        y={curves.y}
        xscale={xscale}
        yscale="si"
        precision={precision}
        probeColors={curves.probeColors}
      />
    </div>
  )
}

PhaseGraph.propTypes = {
  labels: PropTypes.array.isRequired,
  x: PropTypes.array.isRequired,
  phases: PropTypes.array,
  probeColors: PropTypes.object,
  xscale: PropTypes.string,
  precision: PropTypes.number
}
