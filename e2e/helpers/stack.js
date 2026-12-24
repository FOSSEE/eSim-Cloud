// Access to the containers behind the site, for the few checks HTTP cannot do.
const { execFileSync } = require('child_process')

const project = process.env.E2E_PROJECT || ''
const engine = process.env.E2E_ENGINE || 'podman'

const NO_CONTAINERS =
  'needs the stack\'s containers: run through e2e/run.sh, or set E2E_PROJECT'

const container = service => `${project}_${service}_1`

function run (args, options = {}) {
  return execFileSync(engine, args, {
    encoding: 'utf8', timeout: 60000, stdio: ['ignore', 'pipe', 'pipe'], ...options
  })
}

const exec = (service, ...command) => run(['exec', container(service), ...command])

/** Run a Python expression in Django and return its JSON value. */
function django (code) {
  const out = exec('django', 'python', '-W', 'ignore', 'manage.py', 'shell', '-c',
    `import json\n${code}\nprint('E2E=' + json.dumps(value, default=str))`)
  return JSON.parse(out.split('E2E=').pop())
}

const jobRow = taskId => django(
  'from simulationAPI.models import SimulationJob\n' +
  `value = SimulationJob.objects.filter(task_id='${taskId}').values(` +
  "'state', 'attempt', 'submitter', 'kind', 'time_limit').first()")

/**
 * The sign-up code for a user.
 *
 * With the placeholder mail settings of .env.example, Django prints mail to
 * its log instead of sending it, so the code is read from there.
 */
function otpFor (username) {
  // The dev server logs to both streams, and podman keeps them apart
  const log = execFileSync('sh', ['-c', '"$1" logs --since 5m "$2" 2>&1', 'sh',
    engine, container('django')], { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 })
  const mail = log.split(`Hello ${username},`).pop()
  const match = mail !== log && mail.match(/code is: (\d{6})/)
  return match ? match[1] : null
}

const simulatorProcesses = () => exec('celery', 'ps', '-o', 'pid,stat,args').split('\n')
  .map(line => line.trim().split(/\s+/))
  .filter(([, state, ...args]) => state && /\b(ngspice|vvp|nvc)\b/.test(args.join(' ')))
  .map(([pid, state]) => ({ pid, zombie: state.startsWith('Z') }))

/** Process ids of simulators running in the worker container. */
const simulators = () => simulatorProcesses().filter(p => !p.zombie).map(p => p.pid)

/** Dead simulators that nobody has collected. */
const zombies = () => simulatorProcesses().filter(p => p.zombie).map(p => p.pid)

module.exports = {
  available: Boolean(project), NO_CONTAINERS, container, run, exec, django, jobRow, otpFor, simulators, zombies
}
