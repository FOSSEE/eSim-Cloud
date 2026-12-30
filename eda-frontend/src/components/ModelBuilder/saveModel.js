import api from '../../utils/Api'

// authentication in React frontend
function authConfig () {
  const token = localStorage.getItem('esim_auth_token') || localStorage.getItem('esim_token')
  const config = { headers: {} }
  if (token) config.headers.Authorization = `Token ${token}`
  return config
}
/* 1. Validate model name
Remove unnecessary spaces and check whether a name exists.

2. Validate SPICE content
Make sure the editor isn't empty.

3. Decide extension
.lib or .subckt.

4. Create File object
Convert the SPICE text into a browser file.

5. Create FormData
Put file, name and model type together. */
function buildModelFormData ({ name, modelType, spiceText }) {
  const trimmedName = (name || '').trim()
  if (!trimmedName) throw new Error('Please enter a name before saving.')
  if (!spiceText || !spiceText.trim()) throw new Error('Nothing to save yet.')

  const ext = modelType === 'subckt' ? 'subckt' : 'lib'
  const file = new File([spiceText], `${trimmedName}.${ext}`, { type: 'text/plain' })

  const formData = new FormData()
  formData.append('file', file)
  formData.append('name', trimmedName)
  formData.append('model_type', modelType)
  return formData
}

export async function saveCustomModel (payload) {
  const formData = buildModelFormData(payload)
  const res = await api.post('simulation/models/upload', formData, authConfig())
  return res.data
}

export async function listCustomModels () {
  const res = await api.get('simulation/models/', authConfig())
  return res.data
}

export async function getCustomModel (id) {
  const res = await api.get(`simulation/models/${id}`, authConfig())
  return res.data
}

export async function updateCustomModel (id, payload) {
  const formData = buildModelFormData(payload)
  const res = await api.patch(`simulation/models/${id}`, formData, authConfig())
  return res.data
}

export async function deleteCustomModel (id) {
  const res = await api.delete(`simulation/models/${id}`, authConfig())
  return res.data
}
