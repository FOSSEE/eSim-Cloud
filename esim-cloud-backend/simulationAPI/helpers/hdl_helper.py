"""
Compile & run HDL sources (Icarus Verilog / GHDL) and return parsed
VCD waveform data for the Logic Analyzer frontend.

Success payload:
    {'graph': 'vcd', 'stdout': '...', 'timescale': ..., 'endtime': ...,
     'truncated': bool, 'signals': [...]}

Failure payload (celery task still SUCCEEDS, mirroring ngspice_helper):
    {'fail': '<raw tool output>', 'error_help': {summary, hints, codes}}
"""

import glob
import os
import re
import signal
import logging
from . import sandbox
from .vcd_parser import parse_vcd

logger = logging.getLogger(__name__)

GHDL_DEFAULT_STOP_TIME = '1ms'

_VHDL_ENTITY_RE = re.compile(r'^\s*entity\s+(\w+)\s+is', re.I | re.M)
_VLOG_MODULE_RE = re.compile(r'^\s*module\s+(\w+)', re.M)


class Aborted(Exception):
    """The worker lost this job; the result no longer matters."""


class Toolchain:
    """Runs the steps of one HDL job inside its sandbox."""

    def __init__(self, workdir, time_limit, abort=None):
        self.workdir = workdir
        self.deadline = sandbox.Deadline(time_limit)
        self.abort = abort
        self.timed_out = False

    def run(self, cmd):
        """Run one toolchain step; returns (ok, combined_output)."""
        try:
            # iverilog and nvc start helper processes or threads
            step = sandbox.run(cmd, self.workdir, self.deadline, self.abort,
                               processes=64, memory=2048 * sandbox.MB)
        except FileNotFoundError:
            return False, cmd[0] + ': simulator not installed on this server'
        if step.aborted:
            raise Aborted()
        out = (step.stdout + step.stderr).replace(self.workdir + '/', '')
        if step.timed_out:
            self.timed_out = True
            return False, out + '\n%s: timed out after %gs' % (
                cmd[0], self.deadline.seconds)
        if step.returncode == -signal.SIGXFSZ:
            out += ('\n%s: stopped, the output is larger than %d MB. Make '
                    'sure the testbench ends the simulation.' % (
                        cmd[0], sandbox.MAX_FILE // sandbox.MB))
        return step.returncode == 0, out


def _error_help(tool, output):
    """Best-effort structured hints for common HDL tool failures."""
    hints = []
    codes = []
    low = output.lower()
    if 'not installed' in low:
        hints.append('The %s toolchain is missing from the simulation '
                     'server. Contact the administrator.' % tool)
    if 'syntax error' in low or 'parse error' in low:
        hints.append('Check the reported line for a missing semicolon, '
                     'keyword typo or unbalanced begin/end block.')
    if 'timed out' in low:
        hints.append('The simulation ran too long. Make sure the '
                     'testbench calls $finish (Verilog) or that all '
                     'processes eventually wait forever (VHDL).')
    if 'no vcd file' in low:
        hints.append('Add waveform dumping to the testbench: '
                     '$dumpfile("wave.vcd"); $dumpvars(0, <testbench>); '
                     'for Verilog. GHDL dumps automatically via --vcd.')
    for m in re.finditer(r'^(.*?:\d+):', output, re.M):
        codes.append(m.group(1))
    return {
        'summary': output.strip().splitlines()[0] if output.strip()
        else tool + ' failed without output',
        'hints': hints,
        'codes': codes[:10],
    }


def _fail(tool, output):
    logger.error('%s failed:\n%s', tool, output)
    return {'fail': output, 'error_help': _error_help(tool, output)}


def _find_vcd(workdir):
    vcds = sorted((path for path in glob.glob(os.path.join(workdir, '*.vcd'))
                   if not os.path.islink(path)),
                  key=os.path.getmtime, reverse=True)
    return vcds[0] if vcds else None


def _success(workdir, stdout):
    vcd_path = _find_vcd(workdir)
    if vcd_path is None:
        return _fail('simulation', stdout + '\nNo VCD file was produced.')
    with open(vcd_path, 'r', errors='replace') as f:
        parsed = parse_vcd(f.read())
    if not parsed['signals']:
        return _fail('simulation',
                     stdout + '\nNo VCD file was produced. The dump '
                     'contained no signals.')
    parsed['graph'] = 'vcd'
    parsed['stdout'] = stdout[-20000:]
    return parsed


def _exec_iverilog(src_path, tools):
    workdir = tools.workdir
    out_vvp = os.path.join(workdir, 'design.vvp')
    ok, out1 = tools.run(['iverilog', '-g2012', '-o', out_vvp, src_path])
    if not ok:
        return _fail('iverilog', out1)
    # -n: non-interactive; VCD lands in workdir because vvp runs there
    ok, out2 = tools.run(['vvp', '-n', out_vvp])
    if not ok:
        return _fail('vvp', out2)
    return _success(workdir, out1 + out2)


def _exec_ghdl(src_path, tools, stop_time):
    workdir = tools.workdir
    entities = _VHDL_ENTITY_RE.findall(open(src_path, errors='replace')
                                       .read())
    if not entities:
        return _fail('ghdl', 'No VHDL entity found in the source file.')
    top = entities[-1]  # convention: testbench entity declared last
    std = ['--std=08', '--workdir=' + workdir, '--work=work']
    ok, out1 = tools.run(['ghdl', '-a'] + std + [src_path])
    if not ok:
        return _fail('ghdl', out1)
    ok, out2 = tools.run(['ghdl', '-e'] + std + [top])
    if not ok:
        return _fail('ghdl', out2)
    run_cmd = ['ghdl', '-r'] + std + [top, '--vcd=wave.vcd']
    if stop_time:
        run_cmd.append('--stop-time=' + stop_time)
    ok, out3 = tools.run(run_cmd)
    # ghdl -r returns non-zero on assertion failure but may still have
    # dumped a usable VCD — only hard-fail when nothing was dumped.
    if not ok and _find_vcd(workdir) is None:
        return _fail('ghdl', out3)
    return _success(workdir, out1 + out2 + out3)


def ExecHDL(source, simulator, time_limit, stop_time=None, abort=None):
    """Entry point called from the job runner.

    simulator: 'iverilog' | 'ghdl'
    stop_time: GHDL --stop-time value, e.g. '1000ns' (default 1ms)
    Returns None if the run was aborted.
    """
    # Toolchains care about extensions
    name = 'design.v' if simulator == 'iverilog' else 'design.vhdl'
    with sandbox.workspace() as workdir:
        src_path = sandbox.write_input(workdir, name, source)
        tools = Toolchain(workdir, time_limit, abort)
        try:
            if simulator == 'iverilog':
                return _exec_iverilog(src_path, tools)
            if simulator == 'ghdl':
                return _exec_ghdl(src_path, tools,
                                  stop_time or GHDL_DEFAULT_STOP_TIME)
        except Aborted:
            return None
    return _fail(simulator, 'Unknown simulator "%s". Use "iverilog" or '
                 '"ghdl".' % simulator)
