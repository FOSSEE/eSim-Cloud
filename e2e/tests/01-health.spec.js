const { test, expect } = require('../helpers/fixtures')
const { openSimulator, openEditor } = require('../helpers/pages')
const { submitNetlist, finished } = require('../helpers/api')
const { transient } = require('../helpers/netlists')
const stack = require('../helpers/stack')

test.describe('Health', () => {
  test('nginx serves the landing page and the API docs', async ({ request }) => {
    expect((await request.get('/')).status()).toBe(200)
    expect((await request.get('/api/docs')).status()).toBe(200)
  })

  test('the API reaches the database', async ({ request }) => {
    const response = await request.get('/api/save/gallery')
    expect(response.status()).toBe(200)
    expect((await response.json()).length).toBeGreaterThanOrEqual(10)
  })

  test('a worker picks up a job and returns its result', async ({ request }) => {
    const { state, details } = await finished(request, await submitNetlist(request, transient))
    expect(state).toBe('SUCCESS')
    expect(details.data[0].x.length).toBeGreaterThan(10)
  })

  test('all migrations are committed and applied', () => {
    test.skip(!stack.available, stack.NO_CONTAINERS)
    const output = stack.exec('django', 'python', '-W', 'ignore', 'manage.py',
      'makemigrations', '--check', '--dry-run')
    expect(output).toContain('No changes detected')
    expect(stack.exec('django', 'python', '-W', 'ignore', 'manage.py',
      'showmigrations', '--plan')).not.toContain('[ ]')
  })

  // The pageErrors fixture fails these on any uncaught exception
  for (const [name, path, landmark] of [
    ['home', '', 'link:Get started'],
    ['gallery', 'gallery', 'button:Launch in Editor'],
    ['login', 'login', 'button:Sign In'],
    ['sign-up', 'signup', 'button:Sign Up']
  ]) {
    test(`the ${name} page loads without errors`, async ({ page }) => {
      await page.goto(`/eda/#/${path}`)
      const [role, text] = landmark.split(':')
      await expect(page.getByRole('button', { name: text })
        .or(page.getByRole(role, { name: text })).first()).toBeVisible({ timeout: 45000 })
    })
  }

  test('both simulator pages load without errors', async ({ page }) => {
    await openSimulator(page, 'ngspice')
    await openSimulator(page, 'hdl')
  })

  test('the editor offers templates only when it opens empty', async ({ page }) => {
    const wizard = page.locator('#template-wizard-title')
    await openEditor(page, { id: 'gallery21fbdfa6-f8f0-4cd4-bed2-307dda84d43c' })
    await expect(wizard).toHaveCount(0)
    await page.goto('/eda/#/')
    await page.goto('/eda/#/editor')
    await expect(wizard).toBeVisible()
  })
})
