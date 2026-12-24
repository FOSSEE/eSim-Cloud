"""
Durable simulation jobs.

    QUEUED --claim--> RUNNING --finish--> SUCCEEDED | FAILED
       ^                 |
       +-----recover-----+   lease ran out, attempts left

Every transition is one conditional UPDATE, so any number of web processes,
workers and recovery passes can run at once without a coordinator.

* A claim takes a lease and increments ``attempt``. The worker renews the
  lease while it runs. A worker that dies stops renewing.
* ``finish`` only matches the attempt it was given. If the job has moved on,
  the late result is dropped.
* ``recover`` requeues jobs with an expired lease, and fails a job that has
  used all its attempts so one bad netlist cannot kill workers forever.

Leases use the database clock. Worker clocks are never compared.
"""

import logging
import threading
import time
from datetime import timedelta

from django.conf import settings
from django.db import connection, transaction
from django.db.models import F
from django.db.models.functions import Now

from .models import SimulationJob, simulation

logger = logging.getLogger(__name__)

LEASE = timedelta(seconds=settings.SIMULATION_LEASE_SECONDS)
MAX_ATTEMPTS = settings.SIMULATION_MAX_ATTEMPTS

# Round robin between submitters. A job's turn is the number of jobs its
# submitter already has running or queued ahead of it, so somebody who queues
# fifty jobs waits behind somebody who queues one.
_FAIR_ORDER = '''
    SELECT queued.task_id, ROW_NUMBER() OVER (
               ORDER BY queued.position + COALESCE(busy.running, 0),
                        queued.created, queued.task_id) AS place
    FROM (SELECT task_id, submitter, created,
                 ROW_NUMBER() OVER (PARTITION BY submitter
                                    ORDER BY created, task_id) AS position
          FROM {table} WHERE state = 'QUEUED') AS queued
    LEFT JOIN (SELECT submitter, COUNT(*) AS running
               FROM {table} WHERE state = 'RUNNING'
               GROUP BY submitter) AS busy
           ON busy.submitter = queued.submitter
'''.format(table=connection.ops.quote_name(SimulationJob._meta.db_table))
_NEXT_JOBS = _FAIR_ORDER + ' ORDER BY place LIMIT %s'
_PLACE = 'SELECT place FROM (' + _FAIR_ORDER + ') AS line WHERE task_id = %s'


class QueueFull(Exception):
    """The submitter already has too many jobs waiting."""


def wake_worker():
    """Ask a worker to look at the queue. Failure only delays the job."""
    from .tasks import run_next_job
    try:
        run_next_job.apply_async(retry=False)
    except Exception:
        # The job is already stored. recover() sends another wake-up.
        logger.exception('Could not reach the broker')


def submit(kind, payload, submitter, time_limit, task_id=None):
    # Requests racing past this check can exceed the limit by a few jobs.
    # It only has to stop a flood.
    if SimulationJob.objects.filter(
            submitter=submitter, state=SimulationJob.QUEUED
            ).count() >= settings.SIMULATION_MAX_QUEUED_PER_USER:
        raise QueueFull
    fields = {'task_id': task_id} if task_id else {}
    job = SimulationJob.objects.create(
        kind=kind, payload=payload, submitter=submitter,
        time_limit=time_limit, **fields)
    transaction.on_commit(wake_worker)
    return job


def claim_next():
    """Take the next job in fair order, or return None if there is none."""
    while True:
        with connection.cursor() as cursor:
            # Workers racing for the same head of the queue try the next one
            cursor.execute(_NEXT_JOBS, [16])
            candidates = [row[0] for row in cursor.fetchall()]
        if not candidates:
            return None
        for task_id in candidates:
            claimed = SimulationJob.objects.filter(
                task_id=task_id, state=SimulationJob.QUEUED).update(
                    state=SimulationJob.RUNNING, attempt=F('attempt') + 1,
                    started=Now(), lease_expires=Now() + LEASE)
            if claimed:
                return SimulationJob.objects.get(task_id=task_id)


def jobs_ahead(job):
    """How many waiting jobs start before this one. None once it started."""
    with connection.cursor() as cursor:
        cursor.execute(_PLACE, [job.task_id])
        row = cursor.fetchone()
    return row[0] - 1 if row else None


def _held(job):
    return SimulationJob.objects.filter(
        task_id=job.task_id, attempt=job.attempt,
        state=SimulationJob.RUNNING)


def renew(job):
    """Extend the lease. False means another worker owns the job now."""
    return bool(_held(job).update(lease_expires=Now() + LEASE))


def _settle(queryset, task_id, state, result):
    """Move a running job to a final state and store its result with it."""
    with transaction.atomic():
        # The user's record may be missing: HDL IDE runs do not have one
        record = simulation.objects.filter(task_id=task_id)
        stored = record.exists()
        if not queryset.update(state=state, finished=Now(),
                               lease_expires=None, payload={},
                               result=None if stored else result):
            return False
        if stored:
            record.update(result=result)
        return True


def finish(job, result, state=SimulationJob.SUCCEEDED):
    """Store the result, unless this worker no longer holds the job."""
    if _settle(_held(job), job.task_id, state, result):
        return True
    logger.warning('Dropped late result of job %s, attempt %s',
                   job.task_id, job.attempt)
    return False


def failure_result(kind, message):
    """An error in the shape the frontend expects for this kind of job."""
    if kind == SimulationJob.VERILOG:
        return {'compile_log': '[ERROR] ' + message, 'sim_output': '',
                'waveform': {'data': [], 'graph': 'false'}, 'success': False}
    return {'fail': message,
            'error_help': {'summary': message, 'codes': [], 'hints': [
                'Run the simulation again. If it keeps failing, '
                'simplify the circuit.']}}


def recover():
    """
    Repair jobs whose worker died. Safe to run at any time, anywhere.

    Returns (requeued, failed).
    """
    requeued = failed = 0
    expired = SimulationJob.objects.filter(
        state=SimulationJob.RUNNING, lease_expires__lt=Now())
    for job in list(expired.only('task_id', 'attempt', 'kind')):
        # Matching attempt and expiry again skips a job that was just renewed
        same = expired.filter(task_id=job.task_id, attempt=job.attempt)
        if job.attempt >= MAX_ATTEMPTS:
            failed += _settle(
                same, job.task_id, SimulationJob.FAILED,
                failure_result(job.kind, 'The simulation server stopped '
                               'unexpectedly while running this job.'))
        else:
            requeued += same.update(state=SimulationJob.QUEUED,
                                    lease_expires=None)
    if requeued or failed:
        logger.warning('Recovered jobs: %d requeued, %d failed',
                       requeued, failed)
    # Replace wake-ups the broker may have lost. Extra ones do nothing.
    waiting = SimulationJob.objects.filter(
        state=SimulationJob.QUEUED, created__lt=Now() - LEASE)
    for _ in range(max(requeued, waiting[:32].count())):
        wake_worker()
    return requeued, failed


def recover_if_stuck(job):
    """
    Let a waiting browser trigger recovery.

    Keeps recovery working when the periodic scheduler is down.
    """
    if SimulationJob.objects.filter(
            task_id=job.task_id, state=SimulationJob.RUNNING,
            lease_expires__lt=Now()).exists():
        recover()


def delete_old():
    """Forget finished jobs. Results on simulation records are kept."""
    keep = timedelta(hours=settings.SIMULATION_JOB_RETENTION_HOURS)
    return SimulationJob.objects.filter(
        state__in=(SimulationJob.SUCCEEDED, SimulationJob.FAILED),
        finished__lt=Now() - keep).delete()[0]


class Heartbeat:
    """
    Renew a job's lease from a background thread while it runs.

    ``lost`` is set when the job belongs to someone else, or when the
    database has been out of reach for as long as the lease lasts. The
    sandbox watches it and stops the simulator.
    """

    def __init__(self, job):
        self.job = job
        self.lost = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._beat, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()

    def _beat(self):
        lease = LEASE.total_seconds()
        safe_until = time.monotonic() + lease
        try:
            while not self._stop.wait(lease / 3):
                asked = time.monotonic()
                try:
                    if not renew(self.job):
                        self.lost.set()
                        return
                    safe_until = asked + lease
                except Exception:
                    logger.exception('Could not renew job %s',
                                     self.job.task_id)
                    connection.close()
                    if time.monotonic() >= safe_until:
                        self.lost.set()
                        return
        finally:
            connection.close()  # this thread's own connection
