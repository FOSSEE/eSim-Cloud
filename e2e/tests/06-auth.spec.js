const { test, expect, unique } = require('../helpers/fixtures')
const stack = require('../helpers/stack')

const menuButton = page => page.locator('[aria-controls="user-menu"]')

async function logIn (page, { username, password }) {
  await page.goto('/eda/#/login')
  await page.locator('#email').fill(username)
  await page.locator('#password').fill(password)
  await page.getByRole('button', { name: 'Sign In', exact: true }).click()
}

test.describe('Accounts', () => {
  test('sign up, confirm the code, log in and log out', async ({ page }) => {
    test.skip(!stack.available, stack.NO_CONTAINERS)
    // A browser dialog here once showed the code to whoever signed up
    const dialogs = []
    page.on('dialog', dialog => { dialogs.push(dialog.message()); return dialog.dismiss() })
    const username = unique('ui')
    const user = { username, password: `Pw-${username}-9` }

    await page.goto('/eda/#/signup')
    await page.locator('#username').fill(username)
    await page.locator('#email').fill(`${username}@example.com`)
    await page.locator('#password').fill(user.password)
    await page.getByRole('button', { name: 'Sign Up', exact: true }).click()

    const code = page.locator('#otp')
    await expect(code).toBeVisible()
    let otp
    await expect.poll(() => (otp = stack.otpFor(username))).toBeTruthy()
    await expect(page.locator('body')).not.toContainText(otp)

    await code.fill(otp === '111111' ? '222222' : '111111')
    await page.getByRole('button', { name: /Verify OTP/ }).click()
    await expect(page.getByText(/invalid otp/i)).toBeVisible()

    await code.fill(otp)
    await page.getByRole('button', { name: /Verify OTP/ }).click()
    await expect(page).toHaveURL(/#\/login/)

    await logIn(page, user)
    await expect(page).toHaveURL(/#\/dashboard/)
    await menuButton(page).click()
    await expect(page.locator('#user-menu')).toContainText(username)
    await page.getByRole('menuitem', { name: 'Sign out' }).click()
    await expect.poll(() => page.evaluate(() => localStorage.getItem('esim_auth_token'))).toBeFalsy()

    // A private page now asks for the login again
    await page.goto('/eda/#/dashboard')
    await expect(page).toHaveURL(/#\/login/)
    expect(dialogs).toEqual([])
  })

  test('a wrong password is refused with a message', async ({ page, user }) => {
    await logIn(page, { username: user.username, password: 'not the password' })
    await expect(page.getByText(/unable to log in|invalid|incorrect/i)).toBeVisible()
    await expect(page).toHaveURL(/#\/login/)
  })
})
