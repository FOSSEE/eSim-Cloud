"""
Icarus Verilog simulation helper.

Follows the exact same pattern as ngspice_helper.py:
1. Write source files to a unique temp directory
2. Compile with iverilog
3. Simulate with vvp
4. Parse VCD output
5. Clean up and return results
"""

import os
import logging
import re
from . import sandbox
from .hdl_helper import Aborted, Toolchain
from .verilog_vcd_parser import parse_vcd

logger = logging.getLogger(__name__)

SAFE_NAME = re.compile(r'\w[\w .()+-]{0,99}')


def bad_filename(name):
    """Source names become paths in the scratch directory."""
    return not isinstance(name, str) or not SAFE_NAME.fullmatch(name)


def inject_dumpvars(testbench_content, dumpfile_name='dump.vcd'):
    """
    If the testbench does not contain $dumpfile and $dumpvars,
    inject them into the first 'initial begin' block.
    This is a safety net for beginners who forget to add VCD output.
    """
    if '$dumpfile' in testbench_content and '$dumpvars' in testbench_content:
        return testbench_content

    # Find the first 'initial begin' and inject after it
    pattern = r'(initial\s+begin)'
    replacement = (
        r'\1\n'
        '    $dumpfile("' + dumpfile_name + '");\n'
        '    $dumpvars(0);\n'
    )
    modified = re.sub(pattern, replacement, testbench_content, count=1)

    # If no 'initial begin' was found, try 'initial' without 'begin'
    if modified == testbench_content:
        pattern = r'(initial\b)'
        replacement = (
            r'\1 begin\n'
            '    $dumpfile("' + dumpfile_name + '");\n'
            '    $dumpvars(0);\n'
            '    end\n    initial'
        )
        # Don't try this fallback — it's too fragile.
        # Just return as-is and let the user handle it.
        pass

    return modified


def exec_verilog(sources, testbench, time_limit, mode='simulate',
                 compiler='iverilog', abort=None):
    """
    Execute Verilog compilation and simulation.

    Args:
        sources: list of dicts [{"filename": "alu.v", "content": "..."}]
        testbench: dict {"filename": "tb_alu.v", "content": "..."}
        time_limit: seconds allowed for all steps together
        mode: 'simulate' or 'syntax_check'

    Returns:
        dict with keys: compile_log, sim_output, waveform, success,
        or None if the run was aborted
    """
    result = {
        'compile_log': '',
        'sim_output': '',
        'waveform': {"data": [], "graph": "false"},
        'success': False
    }

    if any(bad_filename(f['filename']) for f in sources + [testbench]):
        result['compile_log'] = (
            '[ERROR] File names may only contain letters, digits, '
            'spaces and . _ + - ( )')
        return result

    with sandbox.workspace() as current_dir:
        tools = Toolchain(current_dir, time_limit, abort)
        try:
            return _simulate(sources, testbench, mode, compiler, tools,
                             current_dir, result)
        except Aborted:
            return None


def _vcd_files(workdir):
    paths = (os.path.join(workdir, name) for name in os.listdir(workdir)
             if name.endswith('.vcd'))
    return [path for path in paths
            if not os.path.islink(path) and os.path.getsize(path) > 0]


def _vhdl_name(filename):
    root, ext = os.path.splitext(filename)
    return root + '.vhd' if ext in ('.v', '.sv') else filename


def _simulate(sources, testbench, mode, compiler, tools, workdir, result):
    vhdl = compiler == 'vhdl'
    files = []
    for source in sources + [testbench]:
        name, content = source['filename'], source['content']
        if vhdl:
            name = _vhdl_name(name)
        elif source is testbench:
            content = inject_dumpvars(content)
        path = sandbox.write_input(workdir, name, content)
        if path not in files:
            files.append(path)

    if vhdl:
        done = _run_vhdl(files, testbench, mode, tools, workdir, result)
    else:
        done = _run_verilog(files, compiler, mode, tools, workdir, result)
    if done:
        return result

    vcd_files = _vcd_files(workdir)
    if vcd_files:
        result['waveform'] = parse_vcd(vcd_files[0])
        # Also return the raw VCD for download
        with open(vcd_files[0], 'r', errors='replace') as f:
            result['vcd_raw'] = f.read()
    else:
        # No VCD file: simulation ran but no waveform output
        result['waveform'] = {
            "data": [], "graph": "false",
            "error": "No VCD file generated. Ensure your testbench "
                     "contains $dumpfile and $dumpvars."
        }
    result['success'] = True
    return result


def _run_vhdl(files, testbench, mode, tools, workdir, result):
    """Returns True when result is already final."""
    if mode == 'syntax_check':
        log = ''
        for path in files:
            ok, out = tools.run(['nvc', '-a', path])
            log += out
            if not ok:
                result['compile_log'] = (
                    log + '\n[ERROR] Syntax check failed for ' +
                    os.path.basename(path))
                return True
        result['success'] = True
        result['compile_log'] = '[OK] VHDL Syntax check passed.\n' + log
        return True

    # Dynamically extract the entity name from the testbench VHDL code.
    # When one file holds both the design and the testbench, the testbench
    # entity is conventionally declared last.
    entities = re.findall(r'(?i)entity\s+([a-zA-Z0-9_]+)\s+is',
                          testbench['content'])
    top = entities[-1] if entities else testbench['filename'].split('.')[0]

    # Full simulation: analyze + elaborate + run in ONE nvc invocation.
    # Separate -a / -e / -r processes fail with "missing body for
    # WORK.<ENTITY>" on the NVC 1.11 build used in the container; the
    # combined form is also what upstream documents.
    ok, out = tools.run(['nvc', '-a'] + files + [
        '-e', top, '-r', top, '--wave=dump.vcd', '--format=vcd'])
    if tools.timed_out or (not ok and not _vcd_files(workdir)):
        result['compile_log'] = out + \
            '\n[ERROR] NVC simulation failed for ' + top
        return True
    result['compile_log'] = '[OK] VHDL Compilation successful.'
    result['sim_output'] = out
    return False


def _run_verilog(files, compiler, mode, tools, workdir, result):
    """Returns True when result is already final."""
    vvp_file = os.path.join(workdir, 'sim.vvp')
    command = ['iverilog']
    if compiler == 'systemverilog':
        command.append('-g2012')
    if mode == 'syntax_check':
        command += ['-t', 'null'] + files
    else:
        command += ['-o', vvp_file] + files

    ok, log = tools.run(command)
    if not ok:
        result['compile_log'] = '[ERROR] Compilation failed.\n' + log
        return True
    if mode == 'syntax_check':
        result['success'] = True
        result['compile_log'] = \
            '[OK] Syntax check passed. No errors found.\n' + log
        return True

    result['compile_log'] = '[OK] Compilation successful.\n' + log
    # -n: non-interactive, so $stop ends the run instead of waiting for input
    ok, result['sim_output'] = tools.run(['vvp', '-n', vvp_file])
    if tools.timed_out:
        result['compile_log'] += \
            '\n[ERROR] Process timed out (%gs limit).' % \
            tools.deadline.seconds
        return True
    if not ok and 'stopped, the output' in result['sim_output']:
        result['compile_log'] += '\n[ERROR] ' + \
            result['sim_output'].strip().splitlines()[-1]
        return True
    return False
