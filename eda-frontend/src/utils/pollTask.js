import api from './Api'

const FIRST_DELAY = 300
const MAX_DELAY = 2000
const GROWTH = 1.5
const MAX_NETWORK_ERRORS = 5

const wait = (ms) => new Promise(resolve => setTimeout(resolve, ms))

/**
 * Wait for a simulation to finish.
 *
 * Asks quickly at first, because most circuits finish within a second, then
 * less often. The random part keeps a class that starts together from asking
 * in step.
 *
 * Resolves with { state, details }, or null once isCancelled() is true.
 * Rejects when the server stays unreachable or the timeout passes.
 */
export default async function pollTask (url, {
  onPending = () => {}, isCancelled = () => false, timeout = 10 * 60 * 1000
} = {}) {
  const giveUpAt = Date.now() + timeout
  let delay = FIRST_DELAY
  let errors = 0
  while (!isCancelled()) {
    try {
      const { data } = await api.get(url)
      if (isCancelled()) return null
      if (data.state !== 'PENDING' && data.state !== 'PROGRESS') return data
      errors = 0
      onPending(data)
    } catch (error) {
      const response = error.response
      // 404 carries an explanation in the same shape as a failed run
      if (response && response.status === 404 && response.data &&
          response.data.details) return response.data
      const permanent = response && response.status < 500
      if (permanent || ++errors >= MAX_NETWORK_ERRORS) throw error
    }
    if (Date.now() + delay > giveUpAt) {
      throw new Error('The simulation did not finish in time.')
    }
    await wait(delay * (0.75 + Math.random() / 2))
    delay = Math.min(delay * GROWTH, MAX_DELAY)
  }
  return null
}

/**
 * Text for a job that has not started yet, or null.
 * jobs_ahead is 0 for the next job in line.
 */
export function waitingText ({ state, details }) {
  if (state !== 'PENDING' || !details) return null
  const ahead = details.jobs_ahead
  if (typeof ahead !== 'number') return null
  if (ahead === 0) return 'Waiting for a free simulator. You are next.'
  return 'Waiting for a free simulator. ' + ahead +
    (ahead === 1 ? ' simulation' : ' simulations') + ' ahead of you.'
}

/** Best available text for a failed request. */
export function requestError (error) {
  const data = error.response && error.response.data
  if (!data) return error.message
  if (data.file) return String(data.file)
  return data.error || data.message || data.detail || error.message
}
