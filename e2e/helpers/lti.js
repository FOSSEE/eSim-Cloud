// Plays the part of the LMS: signs LTI 1.1 launches with OAuth 1.0 HMAC-SHA1.
const { createHmac, randomBytes } = require('crypto')
const { expect } = require('@playwright/test')
const { auth } = require('./api')

const encode = text => encodeURIComponent(text)
  .replace(/[!'()*]/g, c => '%' + c.charCodeAt(0).toString(16).toUpperCase())

/** Form fields of a signed launch of `url`. */
function launchFields (url, { key, secret, userId = 'student-1' }) {
  const fields = {
    lti_message_type: 'basic-lti-launch-request',
    lti_version: 'LTI-1p0',
    resource_link_id: 'e2e',
    user_id: userId,
    oauth_consumer_key: key,
    oauth_nonce: randomBytes(16).toString('hex'),
    oauth_timestamp: String(Math.floor(Date.now() / 1000)),
    oauth_signature_method: 'HMAC-SHA1',
    oauth_version: '1.0'
  }
  const parameters = Object.keys(fields).sort()
    .map(name => `${encode(name)}=${encode(fields[name])}`).join('&')
  const base = ['POST', encode(url), encode(parameters)].join('&')
  fields.oauth_signature = createHmac('sha1', `${encode(secret)}&`).update(base).digest('base64')
  return fields
}

/** Launch without a browser. Returns the session the editor would get. */
async function launch (request, app) {
  const response = await request.post(app.url,
    { form: launchFields(app.url, app), maxRedirects: 0 })
  expect(response.status()).toBe(302)
  const location = response.headers().location
  expect(location, 'the launch was accepted').toContain('lti_id=')
  const query = new URLSearchParams(location.split('?').pop())
  return {
    id: query.get('lti_id'), user_id: query.get('lti_user_id'), oauth_nonce: query.get('lti_nonce')
  }
}

const PIXEL = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg' +
  'YPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=='

/** Save a copy of a gallery circuit, owned by `token` or by nobody. */
async function saveCircuit (request, { token, name = 'e2e circuit' } = {}) {
  const gallery = await request.get('/api/save/gallery/gallery151bbd3f-f010-4b90-9125-c48800bfd583')
  const response = await request.post('/api/save', {
    headers: auth(token),
    data: {
      data_dump: (await gallery.json()).data_dump,
      name,
      description: 'made by the e2e suite',
      base64_image: PIXEL,
      version: randomBytes(10).toString('hex'),
      branch: 'master',
      is_arduino: false
    }
  })
  expect(response.status(), (await response.text()).slice(0, 300)).toBe(200)
  return response.json()
}

module.exports = { launch, launchFields, saveCircuit }
