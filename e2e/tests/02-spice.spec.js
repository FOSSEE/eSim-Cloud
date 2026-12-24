const { test, expect } = require('../helpers/fixtures')
const {
  consoleOf, runButton, openSimulator, runSpice, expectIdle, expectGraphs, signal, valueAt
} = require('../helpers/pages')
const { submitNetlist, finished } = require('../helpers/api')
const netlists = require('../helpers/netlists')
const stack = require('../helpers/stack')

const SUCCESS = 'Simulation completed successfully'

test.describe('SPICE simulator', () => {
  test('transient analysis draws the waveform to scale', async ({ page }) => {
    await runSpice(page, netlists.transient)
    await expect(consoleOf(page)).toContainText(SUCCESS)
    await expect(consoleOf(page)).toContainText('Waveform data loaded')
    await expectIdle(page)

    const [graph] = await expectGraphs(page)
    expect(graph.labels[0]).toBe('time')
    expect(graph.xTitle).toMatch(/^Time in/)
    // RC charging: 63% of 5 V after one time constant (0.1 ms)
    expect(valueAt(graph, 'v(out)', 1e-4)).toBeGreaterThan(2.8)
    expect(valueAt(graph, 'v(out)', 1e-4)).toBeLessThan(3.5)
    expect(valueAt(graph, 'v(out)', 9e-4)).toBeCloseTo(5, 1)
    // ngspice samples unevenly. An axis to scale still has even ticks.
    const ticks = graph.xTicks.map(parseFloat)
    const steps = ticks.slice(1).map((tick, i) => tick - ticks[i])
    expect(Math.max(...steps) - Math.min(...steps)).toBeLessThan(1e-5)
    expect(ticks[ticks.length - 1]).toBeCloseTo(4e-3, 5)
  })

  test('AC analysis draws the magnitude', async ({ page }) => {
    await runSpice(page, netlists.ac)
    await expect(consoleOf(page)).toContainText(SUCCESS)
    const [graph] = await expectGraphs(page, 2)
    expect(graph.xTitle).toMatch(/^frequency in/)
    expect(valueAt(graph, 'v(out)', 10)).toBeCloseTo(1, 2)
    // -3 dB at the corner frequency, 1.59 kHz
    expect(valueAt(graph, 'v(out)', 1585)).toBeCloseTo(0.707, 1)
    expect(valueAt(graph, 'v(out)', 1e5)).toBeLessThan(0.02)
    expect(Math.min(...signal(graph, 'v(out)'))).toBeGreaterThan(0)
  })

  test('AC analysis returns the phase', async ({ request }) => {
    const { details } = await finished(request, await submitNetlist(request, netlists.ac))
    // ngspice prints one table per signal here
    const table = details.data.find(({ labels }) => labels.includes('v(out)'))
    const phase = table.phase[table.labels.indexOf('v(out)') - 1].map(parseFloat)
    const corner = table.x.findIndex(x => parseFloat(x) > 1580)
    expect(phase[0]).toBeGreaterThan(-1)
    expect(phase[corner]).toBeCloseTo(-45, -1)
    expect(phase[phase.length - 1]).toBeLessThan(-85)
  })

  test('AC analysis shows the phase', async ({ page }) => {
    await runSpice(page, netlists.ac)
    await expect(consoleOf(page)).toContainText(SUCCESS)
    await expect(page.locator('.verilog-waveform')).toContainText('Phase (degrees)')
    const [, graph] = await expectGraphs(page, 2)
    expect(graph.xTitle).toMatch(/^frequency in/)
    expect(valueAt(graph, 'phase(v(out))', 10)).toBeCloseTo(0, 0)
    expect(valueAt(graph, 'phase(v(out))', 1585)).toBeCloseTo(-45, -1)
    expect(valueAt(graph, 'phase(v(out))', 1e5)).toBeLessThan(-85)
  })

  test('DC sweep draws a line against the source voltage', async ({ page }) => {
    await runSpice(page, netlists.dcSweep)
    await expect(consoleOf(page)).toContainText(SUCCESS)
    const [graph] = await expectGraphs(page)
    expect(graph.labels[0]).toBe('v-sweep')
    expect(graph.xTitle).toMatch(/^Voltage in/)
    expect(graph.x).toHaveLength(11)
    expect(valueAt(graph, 'v(out)', 5)).toBeCloseTo(2.5, 3)
  })

  test('operating point lists node voltages and currents', async ({ page }) => {
    await runSpice(page, netlists.operatingPoint)
    await expect(consoleOf(page)).toContainText(SUCCESS)
    await expect(consoleOf(page)).toContainText(/V\(out\) = 7\.5 V/)
    await expect(consoleOf(page)).toContainText(/v1#branch = -0\.0025 A/)
  })

  test('nodes named like ngspice constants are kept', async ({ page }) => {
    await runSpice(page, netlists.spice('v1 c 0 dc 9\nr1 c e 1k\nr2 e i 1k\nr3 i 0 1k\n.op'))
    await expect(consoleOf(page)).toContainText(/V\(c\) = 9 V/)
    await expect(consoleOf(page)).toContainText(/V\(e\) = 6 V/)
    await expect(consoleOf(page)).toContainText(/V\(i\) = 3 V/)
  })

  test('a broken netlist gives a readable error', async ({ page }) => {
    await runSpice(page, netlists.broken)
    await expect(consoleOf(page)).toContainText('Simulation failed')
    const errors = page.locator('.verilog-console-line.error')
    await expect(errors.filter({ hasText: /singular matrix|v2/i }).first()).toBeVisible()
    await expect(consoleOf(page)).not.toContainText(/Traceback|undefined|\[object/)
    await expectIdle(page)
  })

  test('a run without an analysis says there are no results', async ({ page }) => {
    await runSpice(page, netlists.noAnalysis)
    await expect(consoleOf(page)).toContainText('Simulation failed')
    // The hint names what to add to the netlist
    await expect(consoleOf(page)).toContainText(/no results|did not run an analysis|no such vector/i)
    await expectIdle(page)
  })

  test('a shell command is refused and not executed', async ({ page }) => {
    await runSpice(page, netlists.shell)
    await expect(consoleOf(page)).toContainText(/not allowed/i)
    await expect(consoleOf(page)).toContainText('shell')
    await expect(consoleOf(page)).not.toContainText('uid=')
    await expectIdle(page)
  })

  test('a netlist file can be uploaded and run', async ({ page }) => {
    await openSimulator(page, 'ngspice')
    await page.locator('input[type=file]').setInputFiles({
      name: 'divider.cir', mimeType: 'text/plain', buffer: Buffer.from(netlists.operatingPoint)
    })
    const tab = page.locator('.verilog-tab', { hasText: 'divider.cir' })
    await tab.click()
    await expect(tab).toHaveClass(/active/)
    await runButton(page).click()
    await expect(consoleOf(page)).toContainText(/V\(out\) = 7\.5 V/)
  })

  test('polling backs off while a job runs', async ({ page }) => {
    const polls = []
    page.on('request', r => /\/status\//.test(r.url()) && polls.push(Date.now()))
    await runSpice(page, netlists.busy(40))
    await expect(consoleOf(page)).toContainText(SUCCESS, { timeout: 60000 })
    const gaps = polls.slice(1).map((time, i) => time - polls[i])
    expect(gaps.length, 'the job ran long enough to measure').toBeGreaterThan(4)
    expect(Math.min(...gaps)).toBeGreaterThan(200)
    expect(Math.max(...gaps)).toBeGreaterThan(900)
  })

  test('a job that has to wait says how many are ahead', async ({ page, request }) => {
    // One for each slot of the worker
    const blockers = [
      await submitNetlist(request, netlists.busy(40)),
      await submitNetlist(request, netlists.busy(40))
    ]
    await runSpice(page, netlists.transient)
    await expect(consoleOf(page)).toContainText(/You are next|ahead of you/)
    await expect(consoleOf(page)).toContainText(SUCCESS, { timeout: 60000 })
    for (const id of blockers) await finished(request, id, 60000)
  })

  test('an endless run stops at the time limit @slow', async ({ page }) => {
    test.setTimeout(150000)
    const polls = []
    page.on('request', r => /\/status\//.test(r.url()) && polls.push(Date.now()))
    await runSpice(page, netlists.endless)
    await expect(consoleOf(page)).toContainText(/time limit/i, { timeout: 100000 })
    await expect(consoleOf(page)).toContainText('Simulation failed')
    await expectIdle(page)
    const gaps = polls.slice(1).map((time, i) => time - polls[i])
    expect(Math.min(...gaps)).toBeGreaterThan(200)
    expect(polls.length).toBeLessThan(60)
    if (stack.available) expect(stack.simulators()).toEqual([])
  })
})
