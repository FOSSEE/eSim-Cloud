import cmath
import copy
import math

from django.test import SimpleTestCase

from ltiAPI.compare import compare_results
from ltiAPI.process_submission import process_submission
from simulationAPI.helpers.ngspice_helper import ExecNetlist

TAIL = '\n.control\nrun\nprint all > data.txt\n.endc\n.end\n'


def graph(x, y, label='out', x_name='time'):
    return {'graph': 'true', 'data': [{
        'labels': [x_name, label], 'x': ['%e' % v for v in x],
        'y': [['%e' % v for v in y]]}]}


def table(**values):
    return {'graph': 'false',
            'data': [[k.replace('__', '#'), '=', v]
                     for k, v in values.items()]}


def sampled(function, count, end=1.0, **kwargs):
    x = [end * i / (count - 1) for i in range(count)]
    return graph(x, [function(v) for v in x], **kwargs)


def wave(t):
    return math.sin(2 * math.pi * t)


class CompareTests(SimpleTestCase):
    def verdict(self, expected, given, label='out'):
        result = compare_results(expected, given, [label])
        if result == 'Same Values':
            return 'same'
        found = [k for k in ('same', 'different', 'missing') if result[k]]
        self.assertEqual(len(found), 1, result)
        return found[0]

    def test_sampling_does_not_matter(self):
        self.assertEqual(
            self.verdict(sampled(wave, 200), sampled(wave, 331)), 'same')

    def test_wrong_waveforms(self):
        good = sampled(wave, 200)
        for wrong in (lambda t: 1.1 * wave(t), lambda t: wave(t) + 0.1,
                      lambda t: -wave(t), lambda t: wave(t + 0.02),
                      lambda t: 0.0, lambda t: wave(2 * t)):
            self.assertEqual(self.verdict(good, sampled(wrong, 200)),
                             'different')

    def test_same_values_in_another_order_are_different(self):
        # The old check compared sets of samples, so this used to pass
        x = [0, 1, 2, 3]
        self.assertEqual(self.verdict(graph(x, [0, 1, 2, 3]),
                                      graph(x, [3, 2, 1, 0])), 'different')

    def test_stopping_early_is_different(self):
        self.assertEqual(self.verdict(sampled(wave, 200),
                                      sampled(wave, 200, end=0.5)),
                         'different')

    def test_ripple_on_a_supply_is_noticed(self):
        good = sampled(lambda t: 5 + 0.1 * wave(t), 200)
        self.assertEqual(self.verdict(good, sampled(lambda t: 5, 200)),
                         'different')

    def test_constant_and_zero_signals(self):
        five, zero = sampled(lambda t: 5, 9), sampled(lambda t: 0, 9)
        self.assertEqual(self.verdict(five, sampled(lambda t: 5, 20)), 'same')
        self.assertEqual(self.verdict(five, sampled(lambda t: 5.2, 20)),
                         'different')
        self.assertEqual(self.verdict(zero, sampled(lambda t: 1e-9, 20)),
                         'same')
        self.assertEqual(self.verdict(zero, sampled(lambda t: 1e-3, 20)),
                         'different')

    def test_small_currents_are_not_rounded_away(self):
        good = sampled(lambda t: 1e-7 * wave(t), 99, label='v1#branch')
        bad = sampled(lambda t: 2e-7 * wave(t), 99, label='v1#branch')
        self.assertEqual(self.verdict(good, bad, 'v1#branch'), 'different')

    def test_vertical_edges(self):
        good = graph([0, 1, 1, 2], [0, 0, 5, 5])
        self.assertEqual(self.verdict(
            good, graph([0, .5, 1, 1, 2], [0, 0, 0, 5, 5])), 'same')

    def test_sweep_direction_does_not_matter(self):
        up = graph([0, 1, 2], [0, 2, 4], x_name='v-sweep')
        down = graph([2, 1, 0], [4, 2, 0], x_name='v-sweep')
        self.assertEqual(self.verdict(up, down), 'same')

    def test_nested_sweep(self):
        x = [0, 1, 2, 0, 1, 2]
        good = graph(x, [0, 1, 2, 0, 3, 6])
        self.assertEqual(self.verdict(
            good, graph(x, [0, 1, 2, 0, 3, 6.0001])), 'same')
        self.assertEqual(self.verdict(
            good, graph(x, [0, 1, 2, 0, 1, 2])), 'different')

    def test_unusable_numbers_are_not_correct(self):
        good = sampled(wave, 9)
        bad = sampled(wave, 9)
        bad['data'][0]['y'][0][3] = 'nan'
        self.assertEqual(self.verdict(good, bad), 'different')

    def test_label_in_another_table_is_found(self):
        good = sampled(wave, 20)
        given = {'graph': 'true', 'data': [
            sampled(wave, 9, label='other')['data'][0],
            sampled(wave, 30)['data'][0]]}
        self.assertEqual(self.verdict(good, given), 'same')

    def test_missing_and_added(self):
        result = compare_results(sampled(wave, 9),
                                 sampled(wave, 9, label='b'), ['out'])
        self.assertEqual((result['missing'], result['added']),
                         (['out'], ['b']))

    def test_operating_point(self):
        good = table(out='5.000000e+00', v1__branch='-1.0e-06')
        close = table(out='5.000100e+00', v1__branch='-1.0e-06')
        wrong = table(out='5.200000e+00', v1__branch='-2.0e-06')
        self.assertEqual(self.verdict(good, close), 'same')
        self.assertEqual(self.verdict(good, wrong), 'different')
        self.assertEqual(self.verdict(good, wrong, 'v1#branch'), 'different')

    def test_failed_or_mismatched_runs_score_zero(self):
        for given in (None, {'fail': 'x', 'error_help': None}, table(out=1),
                      {'graph': 'true', 'data': []}):
            score, comparison, _ = process_submission(
                sampled(wave, 9), given, ['out'])
            self.assertEqual((score, comparison['missing']), (0, ['out']))

    def test_weights(self):
        good = table(a='1', b='2')
        score, _, breakdown = process_submission(
            good, table(a='1', b='3'), ['a', 'b'], {'a': 3, 'b': 1})
        self.assertEqual(score, 0.75)
        self.assertEqual(breakdown['b']['status'], 'different')
        self.assertEqual(process_submission(good, good, None)[0], 1)


class RealCircuitTests(SimpleTestCase):
    """The same circuit with other time steps passes. Other circuits fail."""
    circuits = {
        'rc step': ('v1 in 0 pulse(0 5 0 1n 1n 1m 2m)\nr1 in out {r}\n'
                    'c1 out 0 100n\n.tran {step} 4m', 1000, '10u', '7u'),
        'rc sine': ('v1 in 0 sin(0 1 1k)\nr1 in out {r}\nc1 out 0 100n\n'
                    '.tran {step} 5m', 1000, '10u', '20u'),
        'rectifier': ('v1 in 0 sin(0 5 1k)\nd1 in out dm\nr1 out 0 {r}\n'
                      'c1 out 0 1u\n.model dm d(is=1e-14)\n.tran {step} 5m',
                      1000, '10u', '20u'),
        'rlc': ('v1 in 0 pulse(0 5 0 1n 1n 5m 10m)\nr1 in a {r}\n'
                'l1 a out 10m\nc1 out 0 100n\n.tran {step} 5m',
                50, '1u', '3u'),
        'ac': ('v1 in 0 dc 0 ac 1\nr1 in out {r}\nc1 out 0 100n\n'
               '.ac dec {step} 10 1meg', 1000, '20', '33'),
    }

    def ac_run(self, circuit):
        return ExecNetlist('t\nv1 in 0 dc 0 ac 1\n%s\n.ac dec 20 10 1meg'
                           % circuit + TAIL, 30)

    def test_ac_grading_sees_phase(self):
        low_pass = self.ac_run('r1 in out 1k\nc1 out 0 100n')
        # An inverting gain stage has the same magnitude everywhere
        inverted = self.ac_run(
            'r1 in a 1k\nc1 a 0 100n\ne1 out 0 a 0 -1\nr2 out 0 1k')
        self.assertEqual(
            process_submission(low_pass, low_pass, ['out'])[0], 1)
        self.assertEqual(
            process_submission(low_pass, inverted, ['out'])[0], 0)

    def test_ac_results_saved_before_magnitudes_still_grade(self):
        new = self.ac_run('r1 in out 1k\nc1 out 0 100n')
        wrong = self.ac_run('r1 in out 2k\nc1 out 0 100n')
        old = copy.deepcopy(new)
        for table_ in old['data']:
            phases = table_.pop('phase')
            table_['y'] = [
                ['%e,' % cmath.rect(float(m), math.radians(float(p))).real
                 for m, p in zip(y, phase)]
                for y, phase in zip(table_['y'], phases)]
        for teacher, student, score in (
                (old, new, 1), (new, old, 1), (old, wrong, 0)):
            self.assertEqual(
                process_submission(teacher, student, ['out'])[0], score)

    def test_real_runs(self):
        for name, (text, r, step, other) in self.circuits.items():
            def run(r, step):
                return ExecNetlist(
                    'title\n' + text.format(r=r, step=step) + TAIL, 30)
            with self.subTest(circuit=name):
                teacher = run(r, step)
                self.assertEqual(process_submission(
                    teacher, run(r, other), ['out'])[0], 1)
                self.assertEqual(process_submission(
                    teacher, run(r * 1.25, step), ['out'])[0], 0)
