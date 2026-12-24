"""
Run a simulator on untrusted input.

Netlists and HDL sources come from anonymous users, and the simulators are
programmable: ngspice has a ``shell`` command, HDL can write files. Each run
therefore gets its own unprivileged uid, its own scratch directory, an
environment without the server's secrets, and kernel resource limits. ngspice
also gets a process limit of zero, so the kernel refuses to fork a shell even
when a netlist slips past the checks in netlist_policy.

The whole process group is killed when the run ends for any reason. If the
worker itself is killed, the kernel kills the simulator too.
"""

import ctypes
import os
import random
import resource
import shutil
import signal
import subprocess
import tempfile
import time
from collections import namedtuple
from contextlib import contextmanager

MB = 1024 * 1024
MAX_FILE = 32 * MB        # any single file, including captured output
MAX_OUTPUT = 1 * MB       # how much of stdout/stderr is kept
POLL_SECONDS = 0.02
# One uid per run keeps concurrent runs away from each other's files and
# makes the per-uid process limit a per-run limit.
FIRST_UID, UID_COUNT = 20000, 40000

PR_SET_PDEATHSIG = 1
PR_SET_NO_NEW_PRIVS = 38
_libc = ctypes.CDLL(None, use_errno=True)

Result = namedtuple('Result', 'returncode stdout stderr timed_out aborted')


class Deadline:
    """Wall-clock budget shared by every step of one job."""

    def __init__(self, seconds):
        self.seconds = seconds
        self._end = time.monotonic() + seconds

    def remaining(self):
        return max(0.0, self._end - time.monotonic())


@contextmanager
def workspace():
    """Private scratch directory, outside the publicly served MEDIA_ROOT."""
    path = tempfile.mkdtemp(prefix='esim-sim-')
    try:
        if os.geteuid() == 0:
            uid = random.SystemRandom().randrange(
                FIRST_UID, FIRST_UID + UID_COUNT)
            os.chown(path, uid, uid)
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def write_input(workdir, name, text):
    """Write a source file that the simulator may read but not replace."""
    path = os.path.join(workdir, name)
    with open(path, 'w', encoding='utf-8', errors='replace') as f:
        f.write(text)
    os.chmod(path, 0o644)
    return path


def _limits(uid, processes, memory, cpu_seconds, parent):
    def apply():
        if uid is not None:
            os.setgroups([])
            os.setgid(uid)
            os.setuid(uid)
        # After setuid, which resets the parent-death signal.
        _libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)
        _libc.prctl(PR_SET_PDEATHSIG, signal.SIGKILL, 0, 0, 0)
        if os.getppid() != parent:
            os._exit(1)  # the worker died before the signal was armed
        for limit, value in (
                (resource.RLIMIT_CORE, 0),
                (resource.RLIMIT_NOFILE, 64),
                (resource.RLIMIT_FSIZE, MAX_FILE),
                (resource.RLIMIT_CPU, cpu_seconds),
                (resource.RLIMIT_AS, memory),
                (resource.RLIMIT_NPROC, processes)):
            resource.setrlimit(limit, (value, value))
    return apply


def _kill_group(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait()


def _read(stream):
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(max(0, size - MAX_OUTPUT))
    # PostgreSQL cannot store NUL characters
    return stream.read().decode('utf-8', errors='replace').replace('\0', '')


def run(cmd, cwd, deadline, abort=None, processes=0, memory=1024 * MB):
    """
    Run cmd in cwd until it exits, the deadline passes or abort is set.

    abort is a threading.Event; the job heartbeat sets it when this worker
    has lost the job to another one.
    """
    owner = os.stat(cwd).st_uid
    uid = owner if os.geteuid() == 0 and owner != 0 else None
    env = {'PATH': os.environ.get('PATH', os.defpath), 'HOME': cwd,
           'TMPDIR': cwd, 'LANG': 'C.UTF-8'}
    timed_out = aborted = False
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(
            cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
            stdout=out, stderr=err, start_new_session=True,
            preexec_fn=_limits(uid, processes, memory,
                               int(deadline.seconds) + 5, os.getpid()))
        try:
            while proc.poll() is None:
                if abort is not None and abort.is_set():
                    aborted = True
                    break
                if not deadline.remaining():
                    timed_out = True
                    break
                time.sleep(POLL_SECONDS)
        finally:
            # Also reached when Celery raises SoftTimeLimitExceeded here.
            _kill_group(proc)
        return Result(proc.returncode, _read(out), _read(err),
                      timed_out, aborted)
