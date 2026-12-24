const { test, expect, unique, createAccount } = require('../helpers/fixtures')
const { auth, uploadNetlist, submitNetlist, statusOf, finished } = require('../helpers/api')
const netlists = require('../helpers/netlists')
const stack = require('../helpers/stack')

const testbench = { filename: 'tb.v', content: 'module tb; initial $finish; endmodule' }

test.describe('Simulation API', () => {
  test('a job goes from PENDING to SUCCESS and keeps its result', async ({ request }) => {
    const response = await uploadNetlist(request, netlists.transient)
    expect(response.status()).toBe(200)
    const { state, details } = await response.json()
    expect(state).toBe('PENDING')
    expect(details.task_id).toMatch(/^[0-9a-f-]{36}$/)

    const result = await finished(request, details.task_id)
    expect(result.state).toBe('SUCCESS')
    expect(result.details.graph).toBe('true')
    // Reading a result does not use it up
    expect(await statusOf(request, details.task_id)).toEqual(result)
  })

  test('a circuit that cannot be simulated is a finished job with an explanation', async ({ request }) => {
    const { state, details } = await finished(request, await submitNetlist(request, netlists.broken))
    expect(state).toBe('SUCCESS')
    expect(details.fail).toBeTruthy()
    expect(details.error_help.summary).toBeTruthy()
  })

  test('an unknown job is a 404 with an explanation', async ({ request }) => {
    const response = await request.get('/api/simulation/status/00000000-0000-4000-8000-000000000000')
    expect(response.status()).toBe(404)
    expect((await response.json()).details.fail).toBeTruthy()
  })

  test('unusable uploads are refused', async ({ request }) => {
    expect((await request.post('/api/simulation/upload', { multipart: { a: 'b' } })).status()).toBe(400)
    expect((await uploadNetlist(request, 'binary\0file')).status()).toBe(400)
    expect((await uploadNetlist(request, '*'.repeat(2 * 1024 * 1024 + 1))).status()).toBe(400)
    const hdl = await request.post('/api/simulation/hdl/upload', {
      multipart: {
        simulator: 'cat', file: { name: 'a.v', mimeType: 'text/plain', buffer: Buffer.from('x') }
      }
    })
    expect(hdl.status()).toBe(400)
  })

  test('ways out of the simulator are refused', async ({ request }) => {
    for (const control of ['shell id', '! id', 'source /etc/passwd', 'echo `id`',
      'print all > /code/evil.txt', 'write ../evil.raw']) {
      const id = await submitNetlist(request, netlists.spice(`${netlists.RC}\n.tran 10u 4m`, control))
      const { details } = await finished(request, id)
      expect(details.fail, control).toMatch(/not allowed/i)
      expect(JSON.stringify(details), control).not.toContain('uid=')
    }
    const include = netlists.transient.replace('.tran', '.include /etc/passwd\n.tran')
    const { details } = await finished(request, await submitNetlist(request, include))
    expect(details.fail).toMatch(/not allowed/i)
    expect(details.fail).not.toContain('root:')
  })

  test('HDL file names cannot leave the scratch directory', async ({ request }) => {
    for (const filename of ['../evil.v', '/etc/evil.v', 'a/b.v', '..', '-o.v\n', '..\\evil.v']) {
      const source = { filename, content: 'module a; endmodule' }
      for (const data of [
        { sources: [source], testbench },
        { sources: [], testbench: { ...testbench, filename } }
      ]) {
        const response = await request.post('/api/verilog/upload', { data })
        expect(response.status(), JSON.stringify(filename)).toBe(400)
      }
    }
  })

  test('the verilog endpoint compiles, simulates and checks syntax', async ({ request }) => {
    for (const mode of ['simulate', 'syntax_check']) {
      const response = await request.post('/api/verilog/upload', { data: { sources: [], testbench, mode } })
      expect(response.status()).toBe(200)
      const { task_id: id } = await response.json()
      const { state, details } = await finished(request, id)
      expect([state, details.success]).toEqual(['SUCCESS', true])
    }
  })

  test('history needs a login', async ({ request }) => {
    const response = await request.get('/api/simulation/history/simulator/NgSpiceSimulator')
    expect(response.status()).toBe(401)
  })

  test('a result nobody waits for is still in the history', async ({ request, user }) => {
    const simulationType = unique('t').slice(0, 30)
    await submitNetlist(request, netlists.operatingPoint, { token: user.token, simulationType })
    await expect.poll(async () => {
      const response = await request.get(`/api/simulation/history/simulator/${simulationType}`,
        { headers: auth(user.token) })
      const [run] = await response.json()
      return run && run.result && run.result.graph
    }).toBe('false')
  })

  test('sign-up does not reveal the code', async ({ request }) => {
    const username = unique('otp')
    const response = await request.post('/api/auth/users/',
      { data: { username, email: `${username}@example.com`, password: 'Pw-otp-12345' } })
    expect(response.status()).toBe(201)
    const body = await response.json()
    expect(Object.keys(body).sort()).toEqual(['email', 'id', 'username'])
    expect(JSON.stringify(body)).not.toMatch(/otp"|token/i)
  })
})

test.describe('Queue', () => {
  /** Fill both slots of the worker for a few seconds. */
  const occupy = async (request, options) => {
    const ids = [
      await submitNetlist(request, netlists.busy(60), options),
      await submitNetlist(request, netlists.busy(60), options)
    ]
    for (const id of ids) {
      await expect.poll(async () => (await statusOf(request, id)).state).toBe('PROGRESS')
    }
    return ids
  }

  test('jobs are counted against the account or the address', async ({ request, user }) => {
    test.skip(!stack.available, stack.NO_CONTAINERS)
    const anonymous = await submitNetlist(request, netlists.operatingPoint)
    const known = await submitNetlist(request, netlists.operatingPoint, { token: user.token })
    expect((await finished(request, anonymous)).state).toBe('SUCCESS')
    expect((await finished(request, known)).state).toBe('SUCCESS')
    expect(stack.jobRow(anonymous)).toMatchObject({ kind: 'spice', attempt: 1, submitter: expect.stringMatching(/^ip:\S+/) })
    expect(stack.jobRow(known)).toMatchObject({ kind: 'spice', attempt: 1, submitter: `user:${user.id}` })
  })

  test('somebody with one job does not wait behind somebody with many', async ({ request, user }) => {
    const ids = await occupy(request, { token: user.token })
    for (let i = 0; i < 5; i++) {
      ids.push(await submitNetlist(request, netlists.operatingPoint, { token: user.token }))
    }
    const last = await statusOf(request, ids[ids.length - 1])
    expect(last).toMatchObject({ state: 'PENDING', details: { jobs_ahead: 4 } })
    const other = await submitNetlist(request, netlists.operatingPoint)
    ids.push(other)
    expect(await statusOf(request, other)).toMatchObject({ state: 'PENDING', details: { jobs_ahead: 0 } })
    for (const id of ids) expect((await finished(request, id, 60000)).state).toBe('SUCCESS')
  })

  test('a flood is stopped with 429, for its sender only', async ({ request }) => {
    test.skip(!stack.available, stack.NO_CONTAINERS)
    const limit = stack.django('from django.conf import settings\n' +
      'value = settings.SIMULATION_MAX_QUEUED_PER_USER')
    test.skip(limit > 300, `the queue limit is ${limit}, too many uploads for a test`)
    const { token } = await createAccount(request, 'flood')
    const ids = await occupy(request, { token })
    let refused
    for (let sent = 0; sent < limit + 60 && !refused; sent += 20) {
      const batch = await Promise.all(Array.from({ length: 20 },
        () => uploadNetlist(request, netlists.operatingPoint, { token })))
      for (const response of batch) {
        if (response.status() === 429) refused = response
        else {
          expect(response.status()).toBe(200)
          ids.push((await response.json()).details.task_id)
        }
      }
    }
    expect(refused, 'an upload was refused').toBeTruthy()
    expect((await refused.json()).detail).toMatch(/too many/i)
    expect(ids.length).toBeGreaterThanOrEqual(limit)
    // Everybody else is still served
    ids.push(await submitNetlist(request, netlists.operatingPoint))
    // Leave an empty queue behind
    await expect.poll(() => stack.django('from simulationAPI.models import SimulationJob\n' +
      "value = SimulationJob.objects.filter(state__in=('QUEUED', 'RUNNING')).count()"),
    { timeout: 80000, intervals: [2000] }).toBe(0)
  })
})
