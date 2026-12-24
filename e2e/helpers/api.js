// REST calls shared by the specs. `request` is Playwright's request context.
const { expect } = require('@playwright/test')

const auth = token => (token ? { Authorization: `Token ${token}` } : {})

/** POST a netlist. Extra form fields: simulationType, save_id, lti_id, ... */
const uploadNetlist = (request, netlist, { token, name = 'circuit.cir', ...fields } = {}) =>
  request.post('/api/simulation/upload', {
    headers: auth(token),
    multipart: {
      ...fields,
      file: { name, mimeType: 'text/plain', buffer: Buffer.from(netlist) }
    }
  })

async function submitNetlist (request, netlist, options) {
  const response = await uploadNetlist(request, netlist, options)
  expect(response.status(), await response.text()).toBe(200)
  return (await response.json()).details.task_id
}

const statusOf = async (request, taskId) =>
  (await request.get(`/api/simulation/status/${taskId}`)).json()

/** Poll until the job has finished. Returns { state, details }. */
async function finished (request, taskId, timeout = 45000) {
  let last
  await expect.poll(async () => {
    last = await statusOf(request, taskId)
    return last.state
  }, { timeout, intervals: [200, 400, 800] }).toMatch(/^(SUCCESS|FAILURE)$/)
  return last
}

module.exports = { auth, uploadNetlist, submitNetlist, statusOf, finished }
