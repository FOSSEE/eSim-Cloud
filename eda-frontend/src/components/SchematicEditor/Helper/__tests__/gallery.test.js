/* eslint-env jest */
import fs from 'fs'
import path from 'path'
import { schematicStore } from '../../Canvas/schematicStore'
import { compileNetlist, checkErc, powerNetName } from '../../Canvas/dsuNetlist'
import { renderGalleryXML } from '../ToolbarTools'

// The backend is not next to this folder inside the frontend container
const file = path.resolve(__dirname,
  '../../../../../../esim-cloud-backend/workflowAPI/fixtures/gallery_setup.json')
const circuits = fs.existsSync(file)
  ? JSON.parse(fs.readFileSync(file, 'utf8'))
    .filter(({ fields }) => (fields.data_dump || '').startsWith('<mxGraphModel'))
    .map(({ fields }) => [fields.name.trim(), fields.data_dump])
  : []

test('every KiCad ground symbol is node 0, supplies are not', () => {
  const name = (name) => powerNetName({ symbol: 'PWR', name })
  for (const ground of ['GND', 'GNDA', 'GND3', 'GNDPWR', 'Earth', 'Earth_Clean', 'GNDD-RESCUE-x']) {
    expect(name(ground)).toBe('GND')
  }
  for (const supply of ['VCC', '+5V', 'VSS', 'VEE']) expect(name(supply)).toBe(supply)
})

if (circuits.length) {
  test.each(circuits)('gallery circuit can be simulated: %s', (name, xml) => {
    renderGalleryXML(xml)
    const doc = schematicStore.getState()
    expect(checkErc(doc)).toMatchObject({ isValid: true, errorMsg: null })
    expect(compileNetlist(doc).errorMsg).toBeNull()
  })
}
