// `test` with checks every spec wants, and a throwaway account on demand.
const base = require('@playwright/test')
const stack = require('./stack')

let sequence = 0
/** Unique across runs and within one, so the suite can be repeated. */
const unique = prefix =>
  `${prefix}_${Date.now().toString(36)}${process.pid.toString(36)}${sequence++}`

/** Sign up through the API with the code from the mail log. */
async function createAccount (request, prefix = 'e2e') {
  const username = unique(prefix)
  const user = { username, email: `${username}@example.com`, password: `Pw-${username}-9` }
  const signup = await request.post('/api/auth/users/', { data: user })
  base.expect(signup.status(), await signup.text()).toBe(201)
  let token
  await base.expect.poll(() => (token = stack.otpFor(username)),
    { message: 'sign-up code in the django log' }).toBeTruthy()
  const activation = await request.post('/api/auth/users/activation/',
    { data: { email: user.email, token } })
  base.expect(activation.status(), await activation.text()).toBe(204)
  return login(request, user)
}

async function login (request, user) {
  const response = await request.post('/api/auth/user/token/',
    { data: { username: user.username, password: user.password } })
  base.expect(response.status(), await response.text()).toBe(200)
  const { auth_token: token, user_id: id } = await response.json()
  return { ...user, token, id }
}

const test = base.test.extend({
  /** Uncaught exceptions on any page of the test. Must stay empty. */
  pageErrors: [async ({ context }, use) => {
    const errors = []
    context.on('weberror', error => errors.push(error.error().message))
    await use(errors)
    base.expect(errors, 'uncaught errors in the page').toEqual([])
  }, { auto: true }],

  /** One account per run. Set E2E_USER and E2E_PASSWORD to use your own. */
  account: [async ({ playwright }, use, workerInfo) => {
    const { baseURL } = workerInfo.project.use
    const request = await playwright.request.newContext({ baseURL })
    const { E2E_USER: username, E2E_PASSWORD: password } = process.env
    const account = username
      ? await login(request, { username, password })
      : stack.available ? await createAccount(request) : null
    await use(account)
    await request.dispose()
  }, { scope: 'worker' }],

  /** Skips the test when no account can be had, otherwise returns it. */
  user: async ({ account }, use) => {
    test.skip(!account, 'needs an account: ' + stack.NO_CONTAINERS + ', or E2E_USER')
    await use(account)
  },

  /** A page where `user` is logged in. */
  userPage: async ({ page, user }, use) => {
    await page.addInitScript(({ token, id }) => {
      localStorage.setItem('esim_auth_token', token)
      localStorage.setItem('user_id', id)
    }, user)
    await use(page)
  }
})

module.exports = { test, expect: base.expect, unique, createAccount }
