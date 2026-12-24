// What the pages have in common: the two simulator IDEs and the editor.
const { expect } = require('@playwright/test')

const consoleOf = page => page.locator('.verilog-console-content')
const runButton = page => page.locator('.verilog-toolbar-btn.success')
const codeMirror = page => page.locator('.CodeMirror')

/** Open /simulator/ngspice or /simulator/hdl. */
async function openSimulator (page, kind) {
  await page.goto(`/eda/#/simulator/${kind}`)
  await expect(codeMirror(page)).toBeVisible({ timeout: 45000 })
}

/** Replace the text of the active file. */
const setCode = (page, code) => codeMirror(page).evaluate(
  (element, text) => element.CodeMirror.setValue(text), code)

async function runSpice (page, netlist) {
  await openSimulator(page, 'ngspice')
  await setCode(page, netlist)
  await runButton(page).click()
}

/** The run is over, whatever the outcome, and another one can be started. */
const expectIdle = (page, timeout) => expect(runButton(page)).toBeEnabled({ timeout })

/**
 * Props and drawn axes of every Shared/Graph on the page.
 *
 * Charts are pixels, so labels cannot be read from the DOM. React keeps the
 * component on the canvas node, and the component keeps the Chart.js object.
 */
const graphs = page => page.locator('canvas').evaluateAll(nodes => nodes.map(node => {
  const key = Object.keys(node).find(k => /^__react(InternalInstance|Fiber)\$/.test(k))
  let fiber = key && node[key]
  while (fiber && !(fiber.stateNode && fiber.stateNode.lineGraph)) fiber = fiber.return
  if (!fiber) return null
  const { labels, x, y, xscale, yscale, stacked } = fiber.stateNode.props
  const { scales } = fiber.stateNode.lineGraph
  const xAxis = scales['x-axis-0']
  return {
    labels,
    x,
    y,
    xscale,
    yscale,
    stacked: Boolean(stacked),
    xTitle: xAxis.options.scaleLabel.labelString,
    xTicks: xAxis.ticks.map(String),
    yTicks: scales['y-axis-0'].ticks.map(String)
  }
}).filter(Boolean))

/** Wait for `count` graphs with data and return them. */
async function expectGraphs (page, count = 1, timeout = 20000) {
  let found
  await expect.poll(async () => {
    found = await graphs(page)
    return found.filter(g => g.x.length > 1 && g.y.length > 0).length
  }, { timeout }).toBe(count)
  return found
}

/** Values of one signal of a graph. */
function signal (graph, name) {
  const index = graph.labels.indexOf(name)
  expect(index, `${name} is one of ${graph.labels}`).toBeGreaterThan(0)
  return graph.y[index - 1]
}

/** Value of a signal at the sample closest to x. */
function valueAt (graph, name, x) {
  let best = 0
  graph.x.forEach((value, i) => {
    if (Math.abs(value - x) < Math.abs(graph.x[best] - x)) best = i
  })
  return signal(graph, name)[best]
}

// ---- Schematic editor ----

/** Open the editor on a saved or gallery circuit and wait for its parts. */
async function openEditor (page, query) {
  await page.goto(`/eda/#/editor?${new URLSearchParams(query)}`)
  await expect(page.locator('#component-layer [data-component-id]').first())
    .toBeVisible({ timeout: 45000 })
}

// The sidebar is mounted twice, and the copy for small screens stays hidden
const analysisPanel = (page, name) => page.locator('.MuiExpansionPanel-root')
  .filter({ has: page.getByText(name, { exact: true }) })
  .filter({ visible: true })

const historyButton = page => page.locator('#sim-history-open-btn').filter({ visible: true })

/** Fill in one analysis of the Simulate sidebar. Fields are by input id. */
async function simulate (page, name, fields = {}, { initialConditions = false } = {}) {
  if (!await historyButton(page).isVisible()) {
    await page.locator('[title="Simulate"]').first().click()
  }
  const panel = analysisPanel(page, name)
  const button = panel.getByRole('button', { name: /^(Simulate|Run dc solver)$/ })
  if (!await button.isVisible()) await panel.getByText(name, { exact: true }).click()
  // A click on a button that is still sliding into place can miss it
  await expect(panel.locator('.MuiCollapse-entered')).toHaveCount(1)
  for (const [id, value] of Object.entries(fields)) {
    const field = panel.locator(`[id="${id}"]`)
    if (await field.evaluate(e => e.tagName) === 'SELECT') await field.selectOption(value)
    else await field.fill(value)
  }
  if (initialConditions) await panel.locator('#skipInitial').check()
  await button.click()
}

module.exports = {
  consoleOf, runButton, openSimulator, setCode, runSpice, expectIdle,
  graphs, expectGraphs, signal, valueAt, openEditor, simulate, historyButton
}
