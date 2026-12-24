/* eslint-env jest */
import api from '../Api'
import pollTask, { requestError, waitingText } from '../pollTask'

jest.mock('../Api', () => ({ __esModule: true, default: { get: jest.fn() } }))

const reply = (state, details) => Promise.resolve({ data: { state, details } })
const failure = (status, data) =>
  Promise.reject(Object.assign(new Error('failed'), status && { response: { status, data } }))

let now, waits, realSetTimeout

beforeEach(() => {
  api.get.mockReset()
  now = 0
  waits = []
  realSetTimeout = global.setTimeout
  jest.spyOn(Date, 'now').mockImplementation(() => now)
  jest.spyOn(Math, 'random').mockReturnValue(0.5)
  // Time passes instantly, but every wait is recorded
  global.setTimeout = (callback, ms) => {
    waits.push(ms)
    now += ms
    Promise.resolve().then(callback)
  }
})

afterEach(() => {
  global.setTimeout = realSetTimeout
  jest.restoreAllMocks()
})

test('returns a finished result without waiting', async () => {
  api.get.mockReturnValueOnce(reply('SUCCESS', { data: [1] }))
  expect(await pollTask('u')).toEqual({ state: 'SUCCESS', details: { data: [1] } })
  expect(waits).toEqual([])
})

test('waits between requests, longer each time, up to a limit', async () => {
  for (let i = 0; i < 9; i++) api.get.mockReturnValueOnce(reply('PENDING'))
  api.get.mockReturnValueOnce(reply('SUCCESS'))
  await pollTask('u')
  expect(api.get).toHaveBeenCalledTimes(10)
  expect(waits.slice(0, 3)).toEqual([300, 450, 675])
  expect(waits.slice(-1)).toEqual([2000])
})

test('a minute of waiting costs few requests', async () => {
  api.get.mockImplementation(() => reply(now < 60000 ? 'PROGRESS' : 'SUCCESS'))
  await pollTask('u')
  expect(api.get.mock.calls.length).toBeLessThan(40)
})

test('random part keeps browsers out of step', async () => {
  for (const [random, wait] of [[0, 225], [1, 375]]) {
    Math.random.mockReturnValue(random)
    api.get.mockReturnValueOnce(reply('PENDING')).mockReturnValueOnce(reply('SUCCESS'))
    await pollTask('u')
    expect(waits.pop()).toBe(wait)
  }
})

test('failed jobs are results, not errors', async () => {
  api.get.mockReturnValueOnce(reply('FAILURE', { fail: 'x' }))
  expect((await pollTask('u')).details.fail).toBe('x')
  api.get.mockReturnValueOnce(failure(404, { state: 'FAILURE', details: { fail: 'expired' } }))
  expect((await pollTask('u')).details.fail).toBe('expired')
})

test('short outages are survived, long ones are reported', async () => {
  api.get.mockReturnValueOnce(failure()).mockReturnValueOnce(failure(502)).mockReturnValueOnce(reply('SUCCESS'))
  expect((await pollTask('u')).state).toBe('SUCCESS')
  api.get.mockReset()
  api.get.mockImplementation(() => failure(503))
  await expect(pollTask('u')).rejects.toThrow('failed')
  expect(api.get).toHaveBeenCalledTimes(5)
})

test('requests the server refuses are not repeated', async () => {
  api.get.mockImplementation(() => failure(403))
  await expect(pollTask('u')).rejects.toThrow('failed')
  expect(api.get).toHaveBeenCalledTimes(1)
})

test('stops when cancelled, even with an answer on the way', async () => {
  let cancelled = false
  api.get.mockImplementation(() => { cancelled = true; return reply('SUCCESS') })
  expect(await pollTask('u', { isCancelled: () => cancelled })).toBeNull()
  expect(await pollTask('u', { isCancelled: () => true })).toBeNull()
  expect(api.get).toHaveBeenCalledTimes(1)
})

test('gives up after the timeout', async () => {
  api.get.mockImplementation(() => reply('PENDING'))
  await expect(pollTask('u', { timeout: 5000 })).rejects.toThrow('did not finish')
})

test('requestError finds the server message', () => {
  const error = (data) => ({ message: 'm', response: { data } })
  expect(requestError(error({ file: ['too large'] }))).toBe('too large')
  expect(requestError(error({ error: 'bad name' }))).toBe('bad name')
  expect(requestError({ message: 'Network Error' })).toBe('Network Error')
})

test('waitingText explains the queue', () => {
  const text = (state, details) => waitingText({ state, details })
  expect(text('PENDING', { jobs_ahead: 0 })).toMatch('You are next')
  expect(text('PENDING', { jobs_ahead: 1 })).toMatch('1 simulation ahead')
  expect(text('PENDING', { jobs_ahead: 7 })).toMatch('7 simulations ahead')
  // The job started between two queries, or the server is older
  expect(text('PENDING', { jobs_ahead: null })).toBeNull()
  expect(text('PENDING', null)).toBeNull()
  expect(text('PROGRESS', { current_process: 'x' })).toBeNull()
})
