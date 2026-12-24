// Prints what a run came to, from Playwright's JSON report.
const path = require('path')

let report
try {
  report = require(path.join(__dirname, '../test-results/results.json'))
} catch (error) {
  console.log('\nNo tests were run.')
  process.exit()
}

const tests = []
const walk = (suite, file) => {
  for (const spec of suite.specs || []) {
    for (const test of spec.tests) tests.push({ title: `${file}: ${spec.title}`, ...test })
  }
  for (const child of suite.suites || []) walk(child, file)
}
report.suites.forEach(suite => walk(suite, suite.title))

const reason = test => (test.annotations.find(a => /^(skip|fixme)$/.test(a.type)) || {}).description
const known = test => test.annotations.some(a => a.type === 'fixme')
const list = (heading, chosen) => {
  if (!chosen.length) return
  console.log(`\n${heading}`)
  chosen.forEach(t => console.log(`  - ${t.title}${reason(t) ? ` (${reason(t)})` : ''}`))
}

const passed = tests.filter(t => t.status === 'expected')
const failed = tests.filter(t => t.status === 'unexpected')
const skipped = tests.filter(t => t.status === 'skipped')
list('FAILED', failed)
list('Known product bugs (test.fixme)', skipped.filter(known))
list('Skipped', skipped.filter(t => !known(t)))

console.log('\n' + '-'.repeat(60))
console.log(`${failed.length || !tests.length ? 'FAIL' : 'PASS'}: ${passed.length} passed, ` +
  `${failed.length} failed, ${skipped.length} skipped in ${Math.round(report.stats.duration / 1000)} s`)
if (failed.length) {
  console.log('Screenshots and traces: e2e/test-results/ (npx playwright show-trace <trace.zip>)')
}
