import logging
import os

from . import sandbox
from .error_parser import parse_ngspice_error
from .netlist_policy import find_violation
from .parse import extract_data_from_ngspice_output

logger = logging.getLogger(__name__)

"""
Note: a circuit that fails to simulate is a normal result. The error text is
returned as {'fail': ..., 'error_help': ...} and the job still succeeds.
"""


def failure(message, summary=None, hints=(), code=None):
    if summary is None:
        return {'fail': message, 'error_help': parse_ngspice_error(message)}
    return {'fail': message,
            'error_help': {'summary': summary, 'hints': list(hints),
                           'codes': [code] if code else []}}


def ExecNetlist(netlist, time_limit, abort=None):
    """Simulate netlist text. Returns None if the run was aborted."""
    violation = find_violation(netlist)
    if violation:
        return failure(
            violation, 'The netlist uses a blocked command.',
            ['Remove the command and run the simulation again.'], 'blocked')

    with sandbox.workspace() as workdir:
        source = sandbox.write_input(workdir, 'circuit.cir', netlist)
        run = sandbox.run(['ngspice', '-ab', source], workdir,
                          sandbox.Deadline(time_limit), abort)
        if run.aborted:
            return None
        if run.timed_out:
            return failure(
                'time limit exceeded: the simulation ran longer than '
                '%g seconds and was stopped.' % time_limit,
                'The simulation took too long.',
                ['Use a shorter stop time or a larger time step.'],
                'time limit exceeded')
        if "can't allocate" in run.stderr:
            return failure(
                run.stderr.strip(),
                'The simulation needs more memory than the server allows.',
                ['Use a shorter stop time or a larger time step.'],
                'out of memory')
        if run.returncode not in (0, 1):
            # ngspice died on a signal and usually prints nothing, e.g.
            # SIGSEGV on a malformed .model line, or SIGXFSZ on huge output.
            logger.error('ngspice exited with %s:\n%s\nnetlist:\n%s',
                         run.returncode, run.stderr, netlist)
            return failure(run.stderr.strip() or (
                'ngspice crashed (exit code {}) without output. The netlist '
                'contains a construct ngspice cannot parse, or it produces '
                'more output than the server allows. Check component values '
                'and .model lines.').format(run.returncode))

        # When the analysis aborts, the .control block still executes and
        # `print all` dumps ngspice's constants (e, pi, boltz, ...), which
        # would otherwise parse as a plausible result.
        if 'Fatal error' in run.stderr or \
                'simulation(s) aborted' in run.stderr:
            return failure(run.stderr)

        data = os.path.join(workdir, 'data.txt')
        if not os.path.isfile(data) or os.path.islink(data):
            return dict(failure(run.stderr), fail=run.stdout + run.stderr)
        output = extract_data_from_ngspice_output(data)
        if output['data']:
            return output
        if run.stderr.strip():
            return failure(run.stderr)
        return failure(
            'The simulation produced no results.',
            'The netlist did not run an analysis.',
            ['Check that the .control block contains the run command and '
             'that the netlist has an analysis line, such as .tran or .op.'])
