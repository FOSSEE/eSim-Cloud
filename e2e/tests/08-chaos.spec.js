const { test, expect } = require('../helpers/fixtures')
const { submitNetlist, uploadNetlist, statusOf, finished } = require('../helpers/api')
const { runSpice, consoleOf } = require('../helpers/pages')
const netlists = require('../helpers/netlists')
const stack = require('../helpers/stack')

const running = service =>
  stack.run(['inspect', '-f', '{{.State.Running}}', stack.container(service)]).trim() === 'true'

// Breaks containers, so run.sh only allows it on its own stack.
test.describe('Failures @chaos', () => {
  test.skip(!stack.available, stack.NO_CONTAINERS)
  test.setTimeout(240000)

  // Repair the stack whatever happened
  test.afterEach(() => {
    if (stack.run(['inspect', '-f', '{{.State.Paused}}', stack.container('redis')]).trim() === 'true') {
      stack.run(['unpause', stack.container('redis')])
    }
    if (!running('celery')) stack.run(['start', stack.container('celery')])
  })

  const started = async (request, id) => {
    await expect.poll(async () => (await statusOf(request, id)).state).toBe('PROGRESS')
    await expect.poll(() => stack.simulators().length).toBeGreaterThan(0)
  }

  test('a job survives the death of the worker container', async ({ page, request }) => {
    const uploads = []
    page.on('response', r => /simulation\/upload/.test(r.url()) && uploads.push(r.json()))
    await runSpice(page, netlists.busy(80))
    await expect.poll(() => uploads.length).toBe(1)
    const id = (await uploads[0]).details.task_id
    await started(request, id)

    stack.run(['kill', '-s', 'KILL', stack.container('celery')])
    await expect.poll(() => running('celery')).toBe(false)
    stack.run(['start', stack.container('celery')])

    // The open page gets the result without another click
    await expect(consoleOf(page)).toContainText('Simulation completed successfully', { timeout: 180000 })
    expect(uploads).toHaveLength(1)
    expect(stack.jobRow(id)).toMatchObject({ state: 'SUCCEEDED', attempt: 2 })
    expect(stack.simulators()).toEqual([])
    await expect.poll(stack.zombies, { message: 'dead simulators are collected' }).toEqual([])
  })

  test('a killed worker process takes its simulator with it', async ({ request }) => {
    const id = await submitNetlist(request, netlists.busy(80))
    await started(request, id)
    // Parent of ngspice: the pool process that runs the job
    const script = 'for p in /proc/[0-9]*; do ' +
      'if [ "$(cat $p/comm 2>/dev/null)" = ngspice ]; then ' +
      'kill -9 $(awk \'/^PPid/{print $2}\' $p/status); fi; done'
    const before = stack.simulators()
    stack.exec('celery', 'sh', '-c', script)
    await expect.poll(() => stack.simulators().filter(pid => before.includes(pid)),
      { message: 'the old ngspice is gone' }).toEqual([])
    expect((await finished(request, id, 180000)).details.graph).toBe('true')
    expect(stack.jobRow(id).attempt).toBeGreaterThan(1)
    expect(stack.simulators()).toEqual([])
    await expect.poll(stack.zombies, { message: 'dead simulators are collected' }).toEqual([])
  })

  test('uploads are accepted while Redis hangs', async ({ request }) => {
    stack.run(['pause', stack.container('redis')])
    const start = Date.now()
    const response = await uploadNetlist(request, netlists.transient)
    const took = Date.now() - start
    expect(response.status()).toBe(200)
    expect(took).toBeLessThan(8000)
    const id = (await response.json()).details.task_id
    stack.run(['unpause', stack.container('redis')])
    // The wake-up was lost. The periodic recovery sends another.
    expect((await finished(request, id, 90000)).details.graph).toBe('true')
  })
})
