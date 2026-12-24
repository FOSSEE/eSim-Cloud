import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
import unittest

from django.test import SimpleTestCase

from simulationAPI.helpers import sandbox

ROOT = os.geteuid() == 0


def alive(pid):
    try:
        with open('/proc/%d/stat' % pid) as f:
            return f.read().rsplit(')', 1)[1].split()[0] != 'Z'
    except (FileNotFoundError, ProcessLookupError):
        return False


def gone(pid, seconds=3):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if not alive(pid):
            return True
        time.sleep(0.02)
    return False


class SandboxTests(SimpleTestCase):
    def run_shell(self, script, seconds=5, processes=32, **kwargs):
        with sandbox.workspace() as workdir:
            return sandbox.run(['sh', '-c', script], workdir,
                               sandbox.Deadline(seconds),
                               processes=processes, **kwargs)

    def test_returns_output_and_exit_code(self):
        run = self.run_shell('echo out; echo err >&2; exit 3')
        self.assertEqual((run.stdout, run.stderr, run.returncode),
                         ('out\n', 'err\n', 3))
        self.assertFalse(run.timed_out or run.aborted)

    def test_workspace_is_removed_even_after_an_error(self):
        with self.assertRaises(KeyError):
            with sandbox.workspace() as workdir:
                sandbox.write_input(workdir, 'a', 'text')
                raise KeyError()
        self.assertFalse(os.path.exists(workdir))

    def test_deadline_kills_the_whole_process_group(self):
        started = time.monotonic()
        with sandbox.workspace() as workdir:
            run = sandbox.run(
                ['sh', '-c', 'sleep 60 & echo $!; wait'], workdir,
                sandbox.Deadline(0.5), processes=32)
        self.assertTrue(run.timed_out)
        self.assertLess(time.monotonic() - started, 3)
        self.assertTrue(gone(int(run.stdout)))

    def test_background_process_does_not_outlive_a_normal_exit(self):
        run = self.run_shell('sleep 60 & echo $!')
        self.assertFalse(run.timed_out)
        self.assertTrue(gone(int(run.stdout)))

    def test_steps_share_one_deadline(self):
        deadline = sandbox.Deadline(0.6)
        with sandbox.workspace() as workdir:
            first = sandbox.run(['sleep', '0.4'], workdir, deadline)
            second = sandbox.run(['sleep', '0.4'], workdir, deadline)
        self.assertFalse(first.timed_out)
        self.assertTrue(second.timed_out)

    def test_abort_stops_the_run(self):
        abort = threading.Event()
        threading.Timer(0.3, abort.set).start()
        started = time.monotonic()
        run = self.run_shell('sleep 60', seconds=30, abort=abort)
        self.assertTrue(run.aborted)
        self.assertLess(time.monotonic() - started, 3)

    def test_exception_in_the_worker_kills_the_simulator(self):
        # This is how Celery's soft time limit arrives
        class SoftLimit(Exception):
            pass

        def interrupt(*args):
            raise SoftLimit()
        previous = signal.signal(signal.SIGALRM, interrupt)
        self.addCleanup(signal.signal, signal.SIGALRM, previous)
        signal.setitimer(signal.ITIMER_REAL, 0.5)
        with sandbox.workspace() as workdir:
            with self.assertRaises(SoftLimit):
                sandbox.run(['sh', '-c', 'echo $$ > pid; exec sleep 60'],
                            workdir, sandbox.Deadline(30))
            with open(os.path.join(workdir, 'pid')) as f:
                self.assertTrue(gone(int(f.read())))

    def test_simulator_dies_with_a_killed_worker(self):
        code = textwrap.dedent('''
            import sys
            sys.path.insert(0, %r)
            from simulationAPI.helpers import sandbox
            with sandbox.workspace() as workdir:
                print(workdir, flush=True)
                sandbox.run(['sh', '-c', 'echo $$ > pid; exec sleep 60'],
                            workdir, sandbox.Deadline(60))
        ''') % os.getcwd()
        worker = subprocess.Popen([sys.executable, '-c', code],
                                  stdout=subprocess.PIPE)
        self.addCleanup(worker.stdout.close)
        workdir = worker.stdout.readline().decode().strip()
        self.addCleanup(subprocess.call, ['rm', '-rf', workdir])
        pid_file = os.path.join(workdir, 'pid')
        end = time.monotonic() + 5
        while time.monotonic() < end and not (
                os.path.exists(pid_file) and os.path.getsize(pid_file)):
            time.sleep(0.02)
        with open(pid_file) as f:
            pid = int(f.read())
        self.assertTrue(alive(pid))
        worker.kill()
        worker.wait()
        self.assertTrue(gone(pid))

    def test_file_size_limit(self):
        with sandbox.workspace() as workdir:
            run = sandbox.run(['dd', 'if=/dev/zero', 'of=big', 'bs=1M',
                               'count=100'], workdir, sandbox.Deadline(10))
            size = os.path.getsize(os.path.join(workdir, 'big'))
        self.assertNotEqual(run.returncode, 0)
        self.assertEqual(size, sandbox.MAX_FILE)

    def test_endless_output_is_cut_off(self):
        run = self.run_shell('yes', seconds=20)
        self.assertFalse(run.timed_out)
        self.assertEqual(len(run.stdout), sandbox.MAX_OUTPUT)

    def test_memory_limit(self):
        with sandbox.workspace() as workdir:
            run = sandbox.run(
                [sys.executable, '-c', 'x = bytearray(600 * 1024 * 1024)'],
                workdir, sandbox.Deadline(10), memory=300 * sandbox.MB)
        self.assertIn('MemoryError', run.stderr)

    def test_output_never_contains_nul(self):
        self.assertEqual(self.run_shell(r"printf 'a\0b'").stdout, 'ab')

    def test_server_secrets_are_not_inherited(self):
        os.environ['SANDBOX_TEST_SECRET'] = 'hunter2'
        self.addCleanup(os.environ.pop, 'SANDBOX_TEST_SECRET')
        run = self.run_shell('env; cat /proc/$PPID/environ')
        self.assertIn('HOME=', run.stdout)
        self.assertNotIn('hunter2', run.stdout)

    @unittest.skipUnless(ROOT, 'needs root to switch users')
    def test_runs_as_its_own_unprivileged_user(self):
        first, second = (self.run_shell('id -u; id -G; whoami').stdout
                         for _ in range(2))
        self.assertGreaterEqual(int(first.split()[0]), sandbox.FIRST_UID)
        self.assertEqual(first.split()[0], first.split()[1])
        self.assertNotEqual(first, second)

    @unittest.skipUnless(ROOT, 'needs root to switch users')
    def test_cannot_read_another_run(self):
        with sandbox.workspace() as other:
            sandbox.write_input(other, 'answer', 'private')
            run = self.run_shell('cat %s/answer' % other)
        self.assertNotEqual(run.returncode, 0)
        self.assertNotIn('private', run.stdout)

    @unittest.skipUnless(ROOT, 'needs root to switch users')
    def test_cannot_write_to_the_application(self):
        target = os.path.join(os.getcwd(), 'sandbox_escape')
        run = self.run_shell('touch %s' % target)
        self.assertNotEqual(run.returncode, 0)
        self.assertFalse(os.path.exists(target))

    def test_process_limit_blocks_a_fork(self):
        run = self.run_shell('/bin/true & wait; echo forked', processes=0)
        self.assertNotIn('forked', run.stdout)
