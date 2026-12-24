import logging
import math
import time

from celery import shared_task
from django.db import DataError
from django.db.models import F

from . import jobs
from .helpers.hdl_helper import ExecHDL
from .helpers.iverilog_helper import exec_verilog
from .helpers.ngspice_helper import ExecNetlist
from .models import SimulationJob, runtimeStat

logger = logging.getLogger(__name__)


def _simulate(job, abort):
    data = job.payload
    if job.kind == SimulationJob.SPICE:
        return ExecNetlist(data['source'], job.time_limit, abort)
    if job.kind == SimulationJob.HDL:
        return ExecHDL(data['source'], data['simulator'], job.time_limit,
                       data.get('stop_time'), abort)
    return exec_verilog(data['sources'], data['testbench'], job.time_limit,
                        data['mode'], data['compiler'], abort)


def _record_runtime(seconds):
    seconds = math.ceil(seconds)
    runtimeStat.objects.get_or_create(exec_time=seconds)
    runtimeStat.objects.filter(exec_time=seconds).update(qty=F('qty') + 1)


@shared_task(ignore_result=True)
def run_next_job():
    """
    Run whichever job is next in line.

    The message carries no job id: the queue order lives in the database.
    """
    job = jobs.claim_next()
    if job is None:
        return
    logger.info('Job %s (%s) attempt %d started',
                job.task_id, job.kind, job.attempt)
    started = time.monotonic()
    state = SimulationJob.SUCCEEDED
    with jobs.Heartbeat(job) as heartbeat:
        try:
            result = _simulate(job, heartbeat.lost)
        except Exception:
            logger.exception('Job %s failed', job.task_id)
            state = SimulationJob.FAILED
            result = jobs.failure_result(
                job.kind, 'The server could not run this simulation.')
        if result is None:
            logger.warning('Job %s attempt %d lost its lease',
                           job.task_id, job.attempt)
            return
        # Still inside the heartbeat, so storing a large result cannot
        # outlive the lease.
        try:
            stored = jobs.finish(job, result, state)
        except (DataError, ValueError):
            # Something the database cannot hold. Retrying would not help.
            logger.exception('Job %s has an unusable result', job.task_id)
            state = SimulationJob.FAILED
            stored = jobs.finish(job, jobs.failure_result(
                job.kind, 'The simulation result could not be stored.'),
                state)
    if stored:
        runtime = time.monotonic() - started
        _record_runtime(runtime)
        # A circuit that ngspice rejects is a finished job, not a server fault
        rejected = isinstance(result, dict) and 'fail' in result
        logger.info('Job %s %s in %.2fs%s', job.task_id, state, runtime,
                    ' (simulation error)' if rejected else '')


@shared_task(ignore_result=True)
def recover_jobs():
    jobs.recover()


@shared_task(ignore_result=True)
def delete_old_jobs():
    jobs.delete_old()
