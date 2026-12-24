const { test, expect } = require('../helpers/fixtures')
const { finished, statusOf } = require('../helpers/api')
const {
  openEditor, simulate, expectGraphs, signal, valueAt, historyButton
} = require('../helpers/pages')

const max = values => Math.max(...values)
const min = values => Math.min(...values)

// Every eSim circuit of the gallery, with a transient run that shows what it
// does. Needs the current gallery_setup fixture: run.sh loads it.
const GALLERY = [
  {
    name: 'Voltage Divider',
    id: 'gallery21fbdfa6-f8f0-4cd4-bed2-307dda84d43c',
    run: { step: '0.1m', stop: '10m' },
    check: g => expect(valueAt(g, 'n2', 5e-3) / valueAt(g, 'n1', 5e-3)).toBeCloseTo(2 / 3, 3)
  }, {
    name: 'RC Circuit',
    id: 'gallery151bbd3f-f010-4b90-9125-c48800bfd583',
    run: { step: '0.1m', stop: '50m' },
    check: g => { // 5 V through tau = 10 ms
      expect(valueAt(g, 'n2', 10e-3)).toBeCloseTo(3.16, 0)
      expect(max(signal(g, 'n2'))).toBeGreaterThan(4.9)
    }
  }, {
    name: 'Shunt Clipper',
    id: 'gallery421feedc-bc85-4c92-88bf-b38ede1cf715',
    run: { step: '0.1m', stop: '10m' },
    check: g => { // Held at a diode drop, below the 1 V input
      expect(max(signal(g, 'n2'))).toBeGreaterThan(0.5)
      expect(max(signal(g, 'n2'))).toBeLessThan(0.9)
    }
  }, {
    name: 'RC Circuit ( Parallel )',
    id: 'gallerydb74d573-abf0-4c89-9238-3035bcaeaa94',
    run: { step: '0.1m', stop: '50m' },
    check: g => {
      const gain = max(signal(g, 'n2')) / max(signal(g, 'n1'))
      expect(gain).toBeGreaterThan(0.3)
      expect(gain).toBeLessThan(0.95)
    }
  }, {
    name: 'Bipolar Amplifier',
    id: 'galleryc6e0e9a9-66a4-486b-b49c-8db2ed4dd09e',
    run: { step: '0.01m', stop: '5m' },
    check: g => {
      const swing = name => max(signal(g, name)) - min(signal(g, name))
      expect(swing('n5') / swing('n1')).toBeGreaterThan(50)
    }
  }, {
    name: 'Dual RC Ladder',
    id: 'gallery5aa827c0-5a3c-4226-86f7-88efbb4e0ec2',
    run: { step: '1m', stop: '1' },
    check: g => { // The second stage lags behind the first
      const lag = g.x[Math.floor(g.x.length / 4)]
      expect(valueAt(g, 'n3', lag)).toBeLessThanOrEqual(valueAt(g, 'n2', lag))
      expect(max(signal(g, 'n3'))).toBeGreaterThan(4)
    }
  }, {
    name: 'AstableMultivibrator',
    id: 'galleryed8541ba-fd41-4837-b37b-b9f19d16b1c7',
    run: { step: '1m', stop: '5' },
    // It starts from a balanced state otherwise, and never oscillates
    options: { initialConditions: true },
    check: g => {
      for (const collector of [signal(g, 'n1'), signal(g, 'n3')]) {
        const switches = collector.filter((v, i) => i && (v > 2.5) !== (collector[i - 1] > 2.5))
        expect(switches.length).toBeGreaterThan(10)
      }
    }
  }, {
    name: 'Half Wave Rectifier ', // had no ground before the fixture was fixed
    id: 'gallery9461d954-1fd0-4d12-96f3-d30c3341ed68',
    run: { step: '0.1m', stop: '50m' },
    check: g => { // One half passes, the other does not
      const output = signal(g, 'n2')
      const [small, large] = [max(output), -min(output)].sort((a, b) => a - b)
      expect(large).toBeGreaterThan(0.2)
      expect(small).toBeLessThan(large / 5)
    }
  }, {
    name: 'Wheatstone Bridge',
    id: 'galleryaf6c23bf-4382-4364-b1f0-d51a7ab232ea',
    run: { step: '0.1m', stop: '10m' },
    check: g => { // Balanced
      expect(valueAt(g, 'n2', 5e-3)).toBeCloseTo(2.5, 3)
      expect(valueAt(g, 'n3', 5e-3)).toBeCloseTo(2.5, 3)
    }
  }, {
    name: 'Resistive Divider, AC input ',
    id: 'gallery9cf1bd31-4498-4769-8239-2cb79d7f2b56',
    run: { step: '10n', stop: '3u' },
    check: g => {
      expect(max(signal(g, 'n2'))).toBeCloseTo(1, 2)
      expect(max(signal(g, 'n1'))).toBeCloseTo(0.667, 2)
    }
  }
]
const RC = GALLERY[1].id
const DIVIDER = GALLERY[0].id

test.describe('Gallery', () => {
  // The editor reports circuit problems, such as a missing ground, in alerts
  let alerts
  test.beforeEach(({ page }) => {
    alerts = []
    page.on('dialog', dialog => { alerts.push(dialog.message()); return dialog.dismiss() })
  })
  test.afterEach(() => expect(alerts).toEqual([]))

  for (const { name, id, run, options, check } of GALLERY) {
    test(`${name.trim()} opens and simulates`, async ({ page }) => {
      await openEditor(page, { id })
      await expect(page.locator('input[value]').first()).toHaveValue(name)
      await simulate(page, 'Transient Analysis', run, options)
      const [graph] = await expectGraphs(page)
      expect(graph.labels[0]).toBe('time')
      check(graph)
    })
  }

  test('the gallery page lists the circuits and opens one', async ({ page, context }) => {
    await page.goto('/eda/#/gallery')
    for (const { name } of GALLERY) {
      await expect(page.getByRole('heading', { name: name.trim(), exact: true })).toBeVisible()
    }
    const [editor] = await Promise.all([
      context.waitForEvent('page'),
      page.locator('.MuiCard-root', { hasText: 'Wheatstone Bridge' })
        .getByRole('button', { name: 'Launch in Editor' }).click()
    ])
    await expect(editor.locator('#component-layer [data-component-id]').first())
      .toBeVisible({ timeout: 45000 })
  })
})

test.describe('Editor results', () => {
  for (const [stop, step, title, end] of [
    ['3u', '10n', 'Time in uS', 3], ['50m', '0.1m', 'Time in mS', 50], ['2', '10m', 'Time in S', 2]
  ]) {
    test(`a run of ${stop} seconds is labelled "${title}"`, async ({ page }) => {
      await openEditor(page, { id: DIVIDER })
      await simulate(page, 'Transient Analysis', { step, stop })
      const [graph] = await expectGraphs(page)
      await expect.poll(async () => (await expectGraphs(page))[0].xTitle).toBe(title)
      const { xTicks } = (await expectGraphs(page))[0]
      expect(parseFloat(xTicks[0])).toBe(0)
      expect(parseFloat(xTicks[xTicks.length - 1])).toBeCloseTo(end, 3)
      expect(graph.x[graph.x.length - 1]).toBeCloseTo(end * { uS: 1e-6, mS: 1e-3, S: 1 }[title.slice(8)], 9)
    })
  }

  test('each signal has a unit prefix that fits it', async ({ page }) => {
    await openEditor(page, { id: DIVIDER })
    await simulate(page, 'Transient Analysis', { step: '0.1m', stop: '10m' })
    const [{ yTicks }] = await expectGraphs(page)
    // 1 V across 3 kOhm: the current is -333 uA and must not be drawn as 0
    expect(yTicks.join('\n')).toMatch(/^-333\.3\d* u/m)
    expect(yTicks.join('\n')).toMatch(/^(666\.6\d* m|0\.66\d*)/m)
    await expect(page.getByText('Waveform Statistics')).toBeVisible()
  })

  test('DC solver lists the node voltages', async ({ page }) => {
    await openEditor(page, { id: DIVIDER })
    await simulate(page, 'DC Solver')
    const row = name => page.locator('tr').filter({ hasText: name })
    await expect(row('V(n1)').first()).toBeVisible()
    await expect(row('V(n2)').first()).toContainText(/666\.6\d*|0\.666/)
  })

  test('DC sweep draws every node against the source', async ({ page }) => {
    await openEditor(page, { id: DIVIDER })
    await simulate(page, 'DC Sweep', { parameter: { index: 1 }, start: '0', stop: '3', step: '0.5' })
    const [graph] = await expectGraphs(page)
    expect(graph.labels[0]).toBe('v-sweep')
    expect(valueAt(graph, 'n2', 3)).toBeCloseTo(2, 3)
  })

  test('AC analysis draws against the frequency', async ({ page }) => {
    await openEditor(page, { id: GALLERY[7].id })
    await simulate(page, 'AC Analysis', { input: 'dec', pointsBydecade: '10', start: '10', stop: '100k' })
    const [graph, phase] = await expectGraphs(page, 2)
    expect(graph.labels[0]).toBe('frequency')
    expect(graph.xTitle).toMatch(/^frequency in \w*Hz$/)
    expect(valueAt(graph, 'n1', 1000)).toBeCloseTo(1, 3)
    expect(valueAt(graph, 'n2', 1e5)).toBeLessThan(valueAt(graph, 'n2', 10))
    // The source of this circuit is connected upside down
    expect(Math.abs(valueAt(phase, 'phase(n1)', 1000))).toBeCloseTo(180, 3)
    expect(phase.labels).toContain('phase(n2)')
  })

  test('a run without its parameters is not sent', async ({ page }) => {
    await openEditor(page, { id: DIVIDER })
    const uploads = []
    page.on('request', r => /simulation\/upload/.test(r.url()) && uploads.push(r.url()))
    await simulate(page, 'Transient Analysis', { step: '', stop: '' })
    await expect(page.getByText(/parameter/i).filter({ visible: true }).first()).toBeVisible()
    expect(uploads).toEqual([])
  })

  test('the history drawer lists runs, survives a reload and can be cleared', async ({ page }) => {
    await openEditor(page, { id: RC })
    await simulate(page, 'Transient Analysis', { step: '0.1m', stop: '50m' })
    await expectGraphs(page)
    await simulate(page, 'DC Solver')
    await expect(page.getByText('V(n1)').filter({ visible: true }).first()).toBeVisible()

    await page.reload()
    await expect(page.locator('#component-layer [data-component-id]').first()).toBeVisible({ timeout: 45000 })
    await page.locator('[title="Simulate"]').first().click()
    await historyButton(page).click()
    // By role, which leaves out the hidden second copy of the drawer
    const runs = page.getByRole('button', { name: /^Simulation run on/ })
    await expect(runs).toHaveCount(2)
    await expect(runs.nth(0)).toContainText('DC Solver')
    await expect(runs.nth(1)).toContainText('Transient')
    await page.getByRole('button', { name: 'Clear History' }).click()
    await expect(runs).toHaveCount(0)
    expect(await page.evaluate(() => localStorage.getItem('esim_simulation_history'))).toBeNull()
  })

  test('closing the page does not lose the run', async ({ page, request }) => {
    await openEditor(page, { id: RC })
    const response = page.waitForResponse(/simulation\/upload/)
    await simulate(page, 'Transient Analysis', { step: '0.1m', stop: '50m' })
    const { details: { task_id: id } } = await (await response).json()
    await page.close()
    expect((await finished(request, id)).state).toBe('SUCCESS')
    expect((await statusOf(request, id)).details.graph).toBe('true')
  })
})
