/** SI prefixes for results, largest first. 'si' stands for no prefix. */
const PREFIXES = [
  ['G', 1e9], ['M', 1e6], ['K', 1e3], ['si', 1],
  ['m', 1e-3], ['u', 1e-6], ['n', 1e-9], ['p', 1e-12]
]

/** The prefix that shows the largest of these values between 1 and 1000. */
export function prefixFor (values) {
  let peak = 0
  for (const value of values) {
    if (Number.isFinite(value)) peak = Math.max(peak, Math.abs(value))
  }
  // Nothing to scale, or only numerical noise around zero
  if (peak < 1e-15) return 'si'
  const fit = PREFIXES.find(([, size]) => peak >= size * (1 - 1e-9))
  return fit ? fit[0] : 'p'
}

/** A number in the given prefix, such as "-38.24 m". */
export function withPrefix (value, prefix, precision) {
  const [name, size] = PREFIXES.find(([key]) => key === prefix)
  const number = (value / size).toFixed(precision)
  return name === 'si' ? number : number + ' ' + name
}
