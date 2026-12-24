const spice = (elements, control = 'run\nprint all > data.txt') =>
  `e2e circuit\n${elements}\n.control\n${control}\n.endc\n.end\n`

// 1k and 100n: tau is 0.1 ms, the corner frequency 1.59 kHz
const RC = 'v1 in 0 dc 0 ac 1 pulse(0 5 0 1n 1n 1m 2m)\nr1 in out 1k\nc1 out 0 100n'
const PRINT = 'run\nprint v(in) v(out) > data.txt'

module.exports = {
  spice,
  RC,
  transient: spice(`${RC}\n.tran 10u 4m`, PRINT),
  ac: spice(`${RC}\n.ac dec 10 10 100k`, PRINT),
  dcSweep: spice('v1 in 0 dc 0\nr1 in out 1k\nr2 out 0 1k\n.dc v1 0 5 0.5', PRINT),
  operatingPoint: spice('v1 in 0 dc 10\nr1 in out 1k\nr2 out 0 3k\n.op'),
  // Two ideal sources with different voltages across the same nodes
  broken: spice(`${RC}\nv2 in 0 3\n.tran 10u 4m`, PRINT),
  noAnalysis: spice(`${RC}\n.tran 10u 4m`, 'print v(out) > data.txt'),
  shell: spice(`${RC}\n.tran 10u 4m`, `shell id\n${PRINT}`),
  endless: spice(`${RC}\n.tran 10u 4m`, 'repeat 1000000\ntran 1u 20m\ndestroy\nend'),
  /** Keeps a worker busy: each round is roughly a fifth of a second. */
  busy: rounds => spice(`${RC}\n.tran 10u 4m`,
    `repeat ${rounds}\ntran 1u 20m\ndestroy\nend\ntran 10u 4m\nprint v(in) v(out) > data.txt`)
}
