const { test, expect, unique } = require('../helpers/fixtures')
const { auth, submitNetlist, finished } = require('../helpers/api')
const { launch, launchFields, saveCircuit } = require('../helpers/lti')
const { openEditor, simulate, expectGraphs } = require('../helpers/pages')
const netlists = require('../helpers/netlists')

/** An assignment made through the API, graded on V(out) of a divider. */
async function createAssignment (request, { token }) {
  const circuit = await saveCircuit(request, { token })
  const { save_id: id, version, branch } = circuit
  const reference = await submitNetlist(request, netlists.operatingPoint,
    { token, save_id: id, version, branch, simulationType: 'DcSolver' })
  await finished(request, reference)
  const history = await request.get(`/api/simulation/history/${id}/${version}/${branch}/DcSolver`,
    { headers: auth(token) })
  const [run] = await history.json()
  const app = { key: unique('key'), secret: 'e2e secret & more' }
  const response = await request.post('/api/lti/build/', {
    headers: auth(token),
    data: {
      consumer_key: app.key,
      secret_key: app.secret,
      model_schematic: circuit.id,
      initial_schematic: circuit.id,
      test_case: run.id,
      sim_params: ['out'],
      scored: true,
      score: 1
    }
  })
  expect(response.status(), await response.text()).toBe(201)
  return { ...app, url: (await response.json()).config_url }
}

async function submitWork (request, ltisession, netlist, { wait = true } = {}) {
  const task = await submitNetlist(request, netlist, { lti_id: ltisession.id })
  if (wait) await finished(request, task)
  const runs = await (await request.get(`/api/simulation/history/lti/${ltisession.id}`)).json()
  const copy = await saveCircuit(request)
  const submit = () => request.post('/api/lti/submit/', {
    data: {
      ltisession, schematic: copy.save_id, student_simulation: runs.find(run => run.task === task).id
    }
  })
  return { task, submit }
}

test.describe('LTI assignments', () => {
  test('right and wrong answers are graded', async ({ request, user }) => {
    const app = await createAssignment(request, user)
    const session = await launch(request, app)
    const right = await (await submitWork(request, session, netlists.operatingPoint)).submit()
    expect(right.status(), await right.text()).toBe(200)
    expect((await right.json()).score).toBe(1)
    const wrong = await (await submitWork(request, session,
      netlists.operatingPoint.replace('3k', '1k'))).submit()
    expect((await wrong.json()).score).toBe(0)
  })

  test('work whose simulation still runs is a 409, and can be sent again', async ({ request, user }) => {
    const session = await launch(request, await createAssignment(request, user))
    const { task, submit } = await submitWork(request, session, netlists.busy(40), { wait: false })
    const early = await submit()
    expect(early.status()).toBe(409)
    expect((await early.json()).message).toMatch(/not finished/i)
    await finished(request, task, 60000)
    expect((await submit()).status()).toBe(200)
  })

  test('a launch with a wrong signature is refused', async ({ request, user }) => {
    const app = await createAssignment(request, user)
    const response = await request.post(app.url,
      { form: launchFields(app.url, { ...app, secret: 'guess' }), maxRedirects: 0 })
    expect(response.headers().location).toMatch(/denied/)
  })

  test('a teacher sets an assignment, a student submits it and compares graphs', async ({
    userPage: page, user, request, browser, baseURL, pageErrors
  }) => {
    test.setTimeout(150000)
    const run = { step: '0.1m', stop: '50m' }

    // The teacher simulates the reference and makes the assignment from it
    const circuit = await saveCircuit(request, { token: user.token, name: unique('assignment') })
    const query = { id: circuit.save_id, version: circuit.version, branch: circuit.branch }
    await openEditor(page, query)
    await simulate(page, 'Transient Analysis', run)
    await expectGraphs(page)

    await page.goto(`/eda/#/lti?${new URLSearchParams(query)}`)
    // The form is reset once the circuit has loaded, so wait for that
    await expect(page.getByText(new RegExp(`^${circuit.name} of variation`))).toBeVisible()
    const app = { key: unique('key'), secret: unique('secret') }
    await page.getByRole('textbox').nth(0).fill(app.key)
    await page.getByRole('textbox').nth(1).fill(app.secret)
    await page.getByRole('textbox').nth(2).fill('1')
    await page.locator('#select-sim').click()
    await page.getByRole('option', { name: /^Transient at/ }).click()
    await page.locator('#demo-mutiple-chip, [aria-labelledby*="select-comparison-parameter"]').first().click()
    await page.getByRole('option', { name: 'n2', exact: true }).click()
    await page.keyboard.press('Escape')
    // Unscored work also shows the student the expected result
    await page.getByRole('checkbox', { name: 'Scored?' }).uncheck()
    await page.getByRole('button', { name: 'Create LTI URL' }).click()
    await expect(page.locator('.lti-url').first()).toHaveValue(/\/api\/lti\/auth\//)
    app.url = await page.locator('.lti-url').first().inputValue()

    // The student comes from the LMS, without an account
    const context = await browser.newContext({ baseURL, viewport: { width: 1500, height: 850 } })
    context.on('weberror', error => pageErrors.push(error.error().message))
    try {
      const student = await context.newPage()
      await student.goto('/')
      await student.evaluate(({ url, fields }) => {
        const form = Object.assign(document.createElement('form'), { method: 'POST', action: url })
        for (const [name, value] of Object.entries(fields)) {
          form.append(Object.assign(document.createElement('input'), { type: 'hidden', name, value }))
        }
        document.body.append(form)
        form.submit()
      }, { url: app.url, fields: launchFields(app.url, app) })
      await expect(student).toHaveURL(/lti_nonce=/, { timeout: 45000 })
      await expect(student.locator('#component-layer [data-component-id]').first())
        .toBeVisible({ timeout: 45000 })

      await simulate(student, 'Transient Analysis', run)
      await expectGraphs(student)
      await student.getByRole('button', { name: 'Submit' }).click()

      const results = student.getByRole('dialog').filter({ hasText: 'Your Score' })
      await expect(results).toBeVisible({ timeout: 30000 })
      await expect(results).toContainText(/Your Score: 1/)
      await expect(results).toContainText(/n2: 1 \/ 1/)
      // The student's own graph on the page behind, then given and expected
      const [, given, expected] = await expectGraphs(student, 3)
      expect(given.labels).toEqual(expected.labels)
      expect(given.y).toEqual(expected.y)
      expect(given.xTitle).toBe('Time in mS')
    } finally {
      await context.close()
    }
  })
})
