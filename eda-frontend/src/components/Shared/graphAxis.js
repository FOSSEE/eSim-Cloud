/**
 * Whether samples can be placed at their true x position.
 *
 * ngspice takes tiny steps around edges and long ones elsewhere, so evenly
 * spaced samples would distort a waveform. Two results keep even spacing:
 * a frequency sweep, whose points are normally spread logarithmically, and a
 * nested DC sweep, whose x returns to the start.
 */
export function hasLinearAxis (xName, x) {
  if (xName === 'frequency' || x.length < 2) return false
  const direction = Math.sign(x[x.length - 1] - x[0])
  return direction !== 0 &&
    x.every((value, i) => i === 0 || (value - x[i - 1]) * direction >= 0)
}
