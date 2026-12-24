from django.test import SimpleTestCase

from simulationAPI.helpers.netlist_policy import find_violation


def control(*lines):
    return 'title\nr1 a 0 1k\n.control\n%s\n.endc\n.end\n' % '\n'.join(lines)


class NetlistPolicyTests(SimpleTestCase):
    def test_blocked(self):
        for netlist in (
                control('shell id'),
                control('run', 'SHELL id'),
                control('run; shell id'),
                control('system id'),
                control('!id'),
                control('echo `id`'),
                control('source /etc/passwd'),
                control('codemodel ./evil.so'),
                control('load ../other/data.raw'),
                control('cd /'),
                control('alias run shell'),
                control('edit'),
                control('print all > /code/manage.py'),
                control('print all >> ../x'),
                control('print all >/tmp/x'),
                control('print all > $HOME/x'),
                control('print all > "/tmp/x"'),
                control('wrdata /tmp/x v(a)'),
                control('write ../x'),
                'title\n*# shell id\n.end',
                'title\n*#shell id\n.end',
                'title\n.include /etc/passwd\n.end',
                'title\n.INC "../secret"\n.end',
                'title\n.lib /etc/passwd tt\n.end',
                'title\n  .control\nshell id\n.endc'):
            with self.subTest(netlist=netlist):
                self.assertIsNotNone(find_violation(netlist))

    def test_allowed(self):
        for netlist in (
                control('run', 'print all > data.txt'),
                control('run', 'print v(a) I(v1) v(a)*2 > data.txt'),
                control('run', 'setplot noise1', 'print all > data.txt'),
                control('let x = v(a) > 1', 'print x>data.txt'),
                control('* shell is only a comment here', '', 'op'),
                control('foreach r 1k 2k', 'alter r1 = $r', 'tran 1u 1m',
                        'end'),
                control('meas tran t1 when v(a)=1', 'plot v(a) / v(b)'),
                control('tran 1u 1m; print v(a)'),
                control('let a=1', 'if a > 0', 'echo yes', 'end'),
                'title\n* shell\nr1 a 0 1k\n.tran 1u 1m\n.end',
                'title\n.include models.lib\n.end',
                'shell game circuit\nr1 a 0 1k\n.op\n.end'):
            with self.subTest(netlist=netlist):
                self.assertIsNone(find_violation(netlist))

    def test_message_names_the_line(self):
        self.assertEqual(
            find_violation(control('run', 'shell id')),
            'Line 5 is not allowed on this server: the command "shell".')
