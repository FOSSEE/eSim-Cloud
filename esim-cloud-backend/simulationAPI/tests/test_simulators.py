"""Runs the real simulators inside the sandbox."""

import cmath
import math
import os
import shutil
import tempfile
from unittest.mock import patch

from django.test import SimpleTestCase

from simulationAPI.helpers.hdl_helper import ExecHDL
from simulationAPI.helpers.iverilog_helper import exec_verilog
from simulationAPI.helpers.ngspice_helper import ExecNetlist

RC = '''RC low-pass
v1 in 0 pulse(0 5 0 1n 1n 1m 2m)
r1 in out 1k
c1 out 0 100n
.tran {step} 2m
.control
run
print all > data.txt
{extra}
.endc
.end
'''


def rc(step='10u', extra=''):
    return RC.format(step=step, extra=extra)


class NgspiceTests(SimpleTestCase):
    def setUp(self):
        # Not the shared /tmp, which running workers use too
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        os.chmod(self.tmp, 0o755)  # simulators run as another user
        patcher = patch.object(tempfile, 'tempdir', self.tmp)
        patcher.start()
        self.addCleanup(patcher.stop)

    def assert_no_leftovers(self):
        self.assertEqual(os.listdir(self.tmp), [])

    def test_transient(self):
        table = ExecNetlist(rc(), 20)['data'][0]
        self.assertEqual(table['labels'][:3], ['time', 'in', 'out'])
        peak = max(float(v) for v in table['y'][1])
        self.assertAlmostEqual(peak, 5, places=2)
        self.assert_no_leftovers()

    def test_operating_point(self):
        result = ExecNetlist('divider\nv1 in 0 10\nr1 in out 1k\n'
                             'r2 out 0 1k\n.op\n.control\nrun\n'
                             'print all > data.txt\n.endc\n.end\n', 20)
        self.assertEqual(result['graph'], 'false')
        values = {row[0]: float(row[2]) for row in result['data']}
        self.assertAlmostEqual(values['out'], 5)

    def test_timeout_reports_and_cleans_up(self):
        result = ExecNetlist(rc(extra='while 1\nlet x = 1\nend'), 1)
        self.assertIn('time limit exceeded', result['fail'])
        self.assertTrue(result['error_help']['hints'])
        self.assert_no_leftovers()

    def test_running_out_of_memory_is_explained(self):
        result = ExecNetlist(rc(step='0.01n'), 20)
        self.assertIn('memory', result['error_help']['summary'])

    def test_broken_circuit_reports_a_failure(self):
        result = ExecNetlist('bad\nv1 a 0 1\nv2 a 0 2\n.op\n.control\nrun\n'
                             'print all > data.txt\n.endc\n.end\n', 20)
        self.assertIn('fail', result)

    def test_missing_analysis_is_a_failure(self):
        self.assertIn('fail', ExecNetlist('x\nr1 a 0 1k\n.end\n', 20))

    def test_shell_is_blocked_with_a_message(self):
        result = ExecNetlist(rc(extra='shell id'), 20)
        self.assertIn('Line 9', result['fail'])

    def test_kernel_blocks_shell_when_the_filter_misses_it(self):
        with tempfile.TemporaryDirectory() as shared:
            os.chmod(shared, 0o777)
            proof = os.path.join(shared, 'proof')
            with patch('simulationAPI.helpers.ngspice_helper.find_violation',
                       return_value=None):
                for command in ('shell touch ' + proof,
                                'system touch ' + proof,
                                '!touch ' + proof,
                                'echo `touch %s`' % proof):
                    ExecNetlist(rc(extra=command), 20)
                    self.assertFalse(os.path.exists(proof), command)

    def test_huge_output_is_stopped(self):
        result = ExecNetlist(rc(step='2n'), 60)
        self.assertIn('fail', result)
        self.assert_no_leftovers()


AND_GATE = '''module and2(input a, input b, output y);
assign y = a & b;
endmodule'''
AND_BENCH = '''module tb; reg a, b; wire y; and2 u(a, b, y);
initial begin a = 1; b = 1; #5 $display("y=%b", y); #5 $finish; end
endmodule'''
VHDL = '''library ieee; use ieee.std_logic_1164.all;
entity tb is end;
architecture sim of tb is signal clk : std_logic := '0'; begin
process begin
  clk <= '1'; wait for 10 ns; clk <= '0'; wait for 10 ns;
  report "vhdl ran"; wait;
end process; end;'''


def source(name, content):
    return {'filename': name, 'content': content}


class AcTests(SimpleTestCase):
    """AC results are checked against theory for a 1k, 100n low pass."""

    def run_ac(self, printed):
        result = ExecNetlist(
            't\nv1 in 0 dc 0 ac 1\nr1 in out 1k\nc1 out 0 100n\n'
            '.ac dec 5 10 100k\n.control\nrun\nprint %s > data.txt\n'
            '.endc\n.end\n' % printed, 20)
        self.assertNotIn('fail', result)
        return {label: (table['x'], y, phase) for table in result['data']
                for label, y, phase in zip(
                    table['labels'][1:], table['y'],
                    table.get('phase') or [None] * len(table['y']))}

    def test_magnitude_and_phase(self):
        curves = self.run_ac('v(in) v(out)')
        for f, y, phase in zip(*curves['v(out)']):
            exact = 1 / complex(1, 2 * math.pi * float(f) * 1e-4)
            self.assertAlmostEqual(float(y), abs(exact), 4)
            self.assertAlmostEqual(float(phase),
                                   math.degrees(cmath.phase(exact)), 2)
        self.assertTrue(all(float(y) == 1 for y in curves['v(in)'][1]))

    def test_decibels_are_left_alone(self):
        (x, y, phase), = self.run_ac('vdb(out)').values()
        self.assertIsNone(phase)
        for f, value in zip(x, y):
            exact = 1 / complex(1, 2 * math.pi * float(f) * 1e-4)
            self.assertAlmostEqual(float(value),
                                   20 * math.log10(abs(exact)), 3)

    def test_mixed_real_and_complex_columns(self):
        curves = self.run_ac('vdb(out) v(out) vdb(in)')
        self.assertEqual(len(curves), 3)
        self.assertAlmostEqual(float(curves['v(out)'][1][0]), 1, 3)


class OperatingPointTests(SimpleTestCase):
    def solve(self, control):
        return ExecNetlist(
            't\nv1 c 0 5\nr1 c e 1k\nr2 e i 1k\nr3 i 0 2k\nr4 c pi 1k\n'
            'r5 pi 0 1k\n.op\n.control\n%s\n.endc\n.end\n' % control, 20)

    def test_nodes_may_be_named_like_constants(self):
        result = self.solve('run\nprint all > data.txt')
        values = {row[0]: float(row[2]) for row in result['data']}
        self.assertEqual({name: values[name] for name in ('c', 'e', 'i')},
                         {'c': 5, 'e': 3.75, 'i': 2.5})
        self.assertEqual(values['pi'], 2.5)

    def test_constants_are_not_a_result(self):
        result = self.solve('print all > data.txt')
        self.assertIn('no results', result['fail'])
        self.assertIn('run', result['error_help']['hints'][0])


class HdlTests(SimpleTestCase):
    def verilog(self, bench, name='tb.v', sources=(), seconds=20, **kwargs):
        return exec_verilog(list(sources), source(name, bench), seconds,
                            **kwargs)

    def test_verilog(self):
        result = self.verilog(AND_BENCH, sources=[source('and.v', AND_GATE)])
        self.assertTrue(result['success'], result)
        self.assertIn('y=1', result['sim_output'])
        self.assertEqual(result['waveform']['graph'], 'true')
        self.assertTrue(result['vcd_raw'].startswith('$'))

    def test_systemverilog(self):
        result = self.verilog(
            'module tb; logic [3:0] n; initial begin n = 5; #1 '
            '$display("n=%0d", n); $finish; end endmodule',
            name='tb.sv', compiler='systemverilog')
        self.assertTrue(result['success'], result)
        self.assertIn('n=5', result['sim_output'])

    def test_vhdl(self):
        result = self.verilog(VHDL, name='tb.vhd', compiler='vhdl')
        self.assertTrue(result['success'], result)
        self.assertIn('vhdl ran', result['sim_output'])
        self.assertEqual(result['waveform']['graph'], 'true')

    def test_syntax_check(self):
        for compiler, good, bad in (
                ('iverilog', 'module tb; endmodule', 'module tb; oops'),
                ('vhdl', VHDL, 'entity oops')):
            check = dict(mode='syntax_check', compiler=compiler)
            self.assertTrue(self.verilog(good, **check)['success'])
            result = self.verilog(bad, **check)
            self.assertFalse(result['success'])
            self.assertIn('error', result['compile_log'].lower())

    def test_endless_simulation_is_stopped(self):
        for compiler, bench in (
                ('iverilog', 'module tb; reg c; initial c = 0; '
                             'always #1 c = c; endmodule'),
                ('vhdl', '''entity tb is end; architecture s of tb is
                    signal c : bit; begin process begin c <= not c;
                    wait for 1 ns; end process; end;''')):
            result = self.verilog(bench, compiler=compiler, seconds=2)
            self.assertFalse(result['success'])
            self.assertIn('timed out', result['compile_log'])

    def test_oversized_waveform_is_explained(self):
        for compiler, bench in (
                ('iverilog', 'module tb; reg c; initial begin c = 0; end '
                             'always #1 c = ~c; endmodule'),
                ('vhdl', '''entity tb is end; architecture s of tb is
                    signal c : bit; begin process begin c <= not c;
                    wait for 1 ns; end process; end;''')):
            result = self.verilog(bench, compiler=compiler, seconds=30)
            self.assertFalse(result['success'])
            self.assertIn('larger than 32 MB', result['compile_log'])

    def test_file_names_cannot_leave_the_workspace(self):
        for name in ('../../tmp/x.v', '/tmp/x.v', '..', '-o', 'a/b.v',
                     'x.v\n', '', None, 5):
            result = self.verilog(AND_BENCH, name=name)
            self.assertFalse(result['success'])
            self.assertIn('File names', result['compile_log'])

    def test_file_names_with_spaces_work(self):
        result = self.verilog(AND_BENCH, name='my bench (1).v',
                              sources=[source('and gate.v', AND_GATE)])
        self.assertTrue(result['success'], result)

    def test_verilog_cannot_write_outside_the_workspace(self):
        target = os.path.join(os.getcwd(), 'verilog_escape')
        self.verilog('module tb; integer f; initial begin '
                     'f = $fopen("%s", "w"); $fdisplay(f, "x"); '
                     '$finish; end endmodule' % target)
        self.assertFalse(os.path.exists(target))

    def test_single_file_upload(self):
        result = ExecHDL('module tb; reg a; initial begin '
                         '$dumpfile("w.vcd"); $dumpvars; a = 1; #1 $finish; '
                         'end endmodule', 'iverilog', 20)
        self.assertEqual(result['graph'], 'vcd', result)
        self.assertTrue(result['signals'])
