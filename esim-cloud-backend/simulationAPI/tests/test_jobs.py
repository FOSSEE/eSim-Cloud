import threading
import time
from collections import Counter
from datetime import timedelta
from unittest.mock import patch

from django.db import connection
from django.db.models import F
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from simulationAPI import jobs
from simulationAPI.models import (SimulationJob, Task, runtimeStat,
                                  simulation)
from simulationAPI.tasks import run_next_job

SPICE = SimulationJob.SPICE


def add(submitter='user:1', kind=SPICE, **fields):
    fields.setdefault('payload', {'source': 'x'})
    return SimulationJob.objects.create(
        kind=kind, submitter=submitter, time_limit=5, **fields)


def expire(job):
    SimulationJob.objects.filter(pk=job.pk).update(
        lease_expires=timezone.now() - timedelta(seconds=1))


def fetch(job):
    return SimulationJob.objects.get(pk=job.pk)


class ProtocolTests(TestCase):
    def setUp(self):
        wake = patch('simulationAPI.jobs.wake_worker')
        self.wake = wake.start()
        self.addCleanup(wake.stop)

    def test_claim_run_finish(self):
        add()
        job = jobs.claim_next()
        self.assertEqual((job.state, job.attempt), ('RUNNING', 1))
        self.assertIsNone(jobs.claim_next())
        self.assertTrue(jobs.finish(job, {'data': [1]}))
        done = fetch(job)
        self.assertEqual((done.state, done.result), ('SUCCEEDED',
                                                     {'data': [1]}))
        self.assertIsNotNone(done.finished)
        self.assertEqual(done.payload, {})

    def test_result_goes_to_the_users_record(self):
        task = Task.objects.create()
        record = simulation.objects.create(task=task, netlist='x')
        add(task_id=task.task_id)
        jobs.finish(jobs.claim_next(), {'data': [1]})
        record.refresh_from_db()
        self.assertEqual(record.result, {'data': [1]})
        self.assertIsNone(SimulationJob.objects.get().result)

    def test_finished_job_never_changes(self):
        add()
        job = jobs.claim_next()
        jobs.finish(job, {'data': 'first'})
        self.assertFalse(jobs.finish(job, {'data': 'second'}))
        self.assertFalse(jobs.renew(job))
        expire(job)
        self.assertEqual(jobs.recover(), (0, 0))
        self.assertEqual(fetch(job).result, {'data': 'first'})

    def test_late_worker_cannot_overwrite_its_successor(self):
        task = Task.objects.create()
        record = simulation.objects.create(task=task, netlist='x')
        add(task_id=task.task_id)
        slow = jobs.claim_next()
        expire(slow)
        self.assertEqual(jobs.recover(), (1, 0))
        successor = jobs.claim_next()
        self.assertEqual(successor.attempt, 2)
        # Late, both while the successor runs and after it is done
        self.assertFalse(jobs.renew(slow))
        self.assertFalse(jobs.finish(slow, {'data': 'late'}))
        self.assertTrue(jobs.finish(successor, {'data': 'right'}))
        self.assertFalse(jobs.finish(slow, {'data': 'late'}))
        record.refresh_from_db()
        self.assertEqual(record.result, {'data': 'right'})

    def test_live_job_is_not_recovered(self):
        add()
        job = jobs.claim_next()
        self.assertEqual(jobs.recover(), (0, 0))
        self.assertTrue(jobs.renew(job))

    def test_job_that_keeps_killing_workers_is_failed(self):
        add()
        for attempt in range(1, jobs.MAX_ATTEMPTS + 1):
            job = jobs.claim_next()
            self.assertEqual(job.attempt, attempt)
            expire(job)
            outcome = jobs.recover()
        self.assertEqual(outcome, (0, 1))
        self.assertIsNone(jobs.claim_next())
        self.assertEqual(fetch(job).state, 'FAILED')
        self.assertIn('fail', fetch(job).result)

    def test_recovery_replaces_lost_wake_ups(self):
        add(created=timezone.now() - timedelta(minutes=5))
        jobs.recover()
        self.wake.assert_called_once_with()

    def test_recovery_leaves_fresh_jobs_to_their_own_wake_up(self):
        add()
        jobs.recover()
        self.wake.assert_not_called()

    def test_old_finished_jobs_are_deleted_but_records_stay(self):
        task = Task.objects.create()
        simulation.objects.create(task=task, netlist='x', result={'a': 1})
        add(task_id=task.task_id)
        jobs.finish(jobs.claim_next(), {'a': 1})
        waiting = add()
        self.assertEqual(jobs.delete_old(), 0)
        SimulationJob.objects.update(
            finished=F('finished') - timedelta(days=9))
        self.assertEqual(jobs.delete_old(), 1)
        self.assertEqual(SimulationJob.objects.get().pk, waiting.pk)
        self.assertEqual(simulation.objects.get().result, {'a': 1})


class FairnessTests(TestCase):
    def order(self, finish=True):
        served = []
        while True:
            job = jobs.claim_next()
            if job is None:
                return ''.join(served)
            served.append(job.submitter)
            if finish:
                jobs.finish(job, {})

    def queue(self, names):
        start = timezone.now()
        for n, name in enumerate(names):
            add(name, created=start + timedelta(seconds=n))

    def test_one_submitter_is_first_come_first_served(self):
        self.queue('aaa')
        order = [jobs.claim_next().created for _ in range(3)]
        self.assertEqual(order, sorted(order))

    def test_flood_does_not_starve_others(self):
        self.queue('aaaaaaaaaabc')
        # With every job still running, turns alternate
        self.assertEqual(self.order(finish=False)[:3], 'abc')

    def test_late_arrival_goes_ahead_of_a_running_flood(self):
        self.queue('aaaa')
        jobs.claim_next()
        jobs.claim_next()
        self.queue('b')
        self.assertEqual(jobs.claim_next().submitter, 'b')

    def test_jobs_ahead_matches_the_order_jobs_start_in(self):
        self.queue('aaabacab')
        jobs.claim_next()
        waiting = list(SimulationJob.objects.filter(state='QUEUED'))
        ahead = {job.pk: jobs.jobs_ahead(job) for job in waiting}
        self.assertEqual(sorted(ahead.values()), list(range(7)))
        first = jobs.claim_next()
        self.assertEqual(ahead[first.pk], 0)
        self.assertIsNone(jobs.jobs_ahead(first))

    def test_waiting_jobs_are_limited_per_submitter(self):
        def submit(name):
            return jobs.submit(SPICE, {}, name, 5)
        with self.settings(SIMULATION_MAX_QUEUED_PER_USER=2):
            submit('a')
            submit('a')
            with self.assertRaises(jobs.QueueFull):
                submit('a')
            submit('b')
            jobs.claim_next()  # a running job no longer counts
            submit('a')

    def test_everything_is_served(self):
        self.queue('abacabad')
        self.assertEqual(Counter(self.order()), Counter('abacabad'))


class ConcurrencyTests(TransactionTestCase):
    def together(self, function, count):
        barrier = threading.Barrier(count)
        results, errors = [], []

        def body():
            try:
                barrier.wait()
                results.append(function())
            except Exception as error:
                errors.append(error)
            finally:
                connection.close()
        threads = [threading.Thread(target=body) for _ in range(count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        return results

    def test_no_job_is_claimed_twice(self):
        for n in range(40):
            add('user:%d' % (n % 3))

        def drain():
            mine = []
            while True:
                job = jobs.claim_next()
                if job is None:
                    return mine
                mine.append(job.pk)
        claimed = sum(self.together(drain, 8), [])
        self.assertEqual(len(claimed), 40)
        self.assertEqual(len(set(claimed)), 40)

    def test_simultaneous_recovery_requeues_once(self):
        with patch('simulationAPI.jobs.wake_worker'):
            for _ in range(5):
                add()
                expire(jobs.claim_next())
            totals = self.together(jobs.recover, 6)
        self.assertEqual(sum(requeued for requeued, _ in totals), 5)
        self.assertEqual(
            set(SimulationJob.objects.values_list('attempt', flat=True)), {1})

    def test_recovery_racing_with_finish_has_one_winner(self):
        for _ in range(15):
            add()
            job = jobs.claim_next()
            expire(job)
            with patch('simulationAPI.jobs.wake_worker'):
                outcomes = self.together(
                    lambda turn=iter((0, 1)): (
                        jobs.recover()[0] if next(turn)
                        else int(jobs.finish(job, {'ok': 1}))), 2)
            self.assertEqual(sum(outcomes), 1)
            SimulationJob.objects.all().delete()

    def test_runtime_statistics_do_not_lose_counts(self):
        from simulationAPI.tasks import _record_runtime
        runtimeStat.objects.create(exec_time=1)
        self.together(lambda: [_record_runtime(0.5) for _ in range(20)], 6)
        self.assertEqual(runtimeStat.objects.get().qty, 120)

    def heartbeat(self, lease=0.3):
        lease = patch.object(jobs, 'LEASE', timedelta(seconds=lease))
        lease.start()
        self.addCleanup(lease.stop)
        add()
        return jobs.claim_next()

    def test_heartbeat_keeps_a_long_job_alive(self):
        job = self.heartbeat()
        with jobs.Heartbeat(job) as heartbeat:
            self.assertFalse(heartbeat.lost.wait(1))
            self.assertEqual(jobs.recover(), (0, 0))
        self.assertTrue(jobs.finish(job, {}))

    def test_heartbeat_notices_a_lost_job(self):
        job = self.heartbeat()
        with jobs.Heartbeat(job) as heartbeat:
            SimulationJob.objects.update(attempt=F('attempt') + 1)
            self.assertTrue(heartbeat.lost.wait(2))

    def test_worker_stops_itself_when_the_database_is_gone(self):
        job = self.heartbeat()
        with patch('simulationAPI.jobs.renew', side_effect=OSError):
            with jobs.Heartbeat(job) as heartbeat:
                self.assertTrue(heartbeat.lost.wait(2))

    def test_brief_database_outage_is_survived(self):
        job = self.heartbeat(lease=0.6)
        real = jobs.renew
        answers = iter([OSError()])

        def flaky(job):
            for error in answers:
                raise error
            return real(job)
        with patch('simulationAPI.jobs.renew', side_effect=flaky):
            with jobs.Heartbeat(job) as heartbeat:
                self.assertFalse(heartbeat.lost.wait(1))

    def test_lost_lease_kills_the_simulator_and_drops_the_result(self):
        source = 'x\nr1 a 0 1\n.control\nwhile 1\nlet x = 1\nend\n.endc\n.end'
        with patch.object(jobs, 'LEASE', timedelta(seconds=0.6)):
            job = add(payload={'source': source})
            worker = threading.Thread(target=self.run_worker)
            worker.start()
            while fetch(job).state != 'RUNNING' and worker.is_alive():
                time.sleep(0.02)
            SimulationJob.objects.update(attempt=F('attempt') + 1)
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(fetch(job).state, 'RUNNING')
        self.assertIsNone(fetch(job).result)

    @staticmethod
    def run_worker():
        try:
            run_next_job()
        finally:
            connection.close()


class WorkerTests(TransactionTestCase):
    def test_crashing_helper_fails_the_job(self):
        job = add()
        with patch('simulationAPI.tasks.ExecNetlist', side_effect=KeyError):
            run_next_job()
        self.assertEqual(fetch(job).state, 'FAILED')
        self.assertIn('fail', fetch(job).result)

    def test_result_the_database_rejects_fails_the_job(self):
        for bad in ({'data': 'a\0b'}, {'data': float('nan')}):
            job = add()
            with patch('simulationAPI.tasks.ExecNetlist', return_value=bad):
                run_next_job()
            self.assertEqual(fetch(job).state, 'FAILED')

    def test_extra_wake_up_does_nothing(self):
        run_next_job()

    def test_broker_outage_does_not_lose_the_job(self):
        with patch('simulationAPI.tasks.run_next_job.apply_async',
                   side_effect=OSError):
            job = jobs.submit(SPICE, {'source': 'x'}, 'user:1', 5)
        self.assertEqual(fetch(job).state, 'QUEUED')
