"""
Reject netlists that try to leave the simulation.

This gives users a clear message. It is not the security boundary: the
sandbox is, because a text filter can always miss a dialect quirk.
"""

import re

# Every interactive ngspice command a lab netlist has a use for. Commands
# that start programs, load code or read other files are left out.
ALLOWED_COMMANDS = frozenset('''
    ac alter altermod asciiplot break compose continue cross dc define
    deftype destroy diff disto display dowhile echo else end fft foreach
    fourier goto if label let linearize listing meas noise op option
    plot print psd pz quit exit repeat reset resume run save sens set setcirc
    setplot setscale setseed settype rusage show showmod spec status step stop strcmp tf
    trace tran undefine undelete unlet unset version while wrdata write
'''.split())

_INCLUDE = re.compile(r'^\s*\.(include|incl|inc|lib)\b\s*(.*)$', re.I)
_REDIRECT = re.compile(r'>+&?\s*(\S+)')
_FILE_COMMANDS = ('wrdata', 'write')


def _outside(path):
    path = path.strip('"\'')
    return path.startswith(('/', '~')) or '..' in path.split('/') \
        or '$' in path


def _control_problem(line):
    if '`' in line:
        return 'command substitution with backquotes'
    for command in line.split(';'):
        words = command.split()
        if not words:
            continue
        name = words[0].lower()
        # "print>file" and "let a=1" are both one word up to the operator
        name = re.split(r'[>=(]', name)[0]
        if name not in ALLOWED_COMMANDS:
            return 'the command "%s"' % words[0][:40]
        targets = _REDIRECT.findall(command) if name in (
            'print', 'echo', 'show', 'showmod', 'listing', 'display',
            'status', 'meas', 'asciiplot', 'fourier', 'version') else []
        if name in _FILE_COMMANDS and len(words) > 1:
            targets.append(words[1])
        for target in targets:
            if _outside(target):
                return 'writing to "%s"' % target[:40]
    return None


def find_violation(netlist):
    """Return a description of the first forbidden construct, or None."""
    in_control = False
    # The first line is always the title, but ngspice still honours a
    # control block there in some modes, so it is checked like the rest.
    for number, raw in enumerate(netlist.splitlines(), 1):
        line = raw.strip()
        lower = line.lower()
        problem = None
        if lower.startswith('.control'):
            in_control = True
        elif lower.startswith('.endc'):
            in_control = False
        elif line.startswith('*#'):
            # ngspice runs "*# command" as if it were in a control block
            problem = _control_problem(line[2:])
        elif in_control and line and line[0] not in '*$#':
            problem = _control_problem(line)
        else:
            include = _INCLUDE.match(line)
            if include and include.group(2).split() and \
                    _outside(include.group(2).split()[0]):
                problem = 'reading "%s"' % include.group(2).split()[0][:40]
        if problem:
            return 'Line %d is not allowed on this server: %s.' % (
                number, problem)
    return None
