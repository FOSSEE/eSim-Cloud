from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from ltiAPI.models import ltiSession
from saveAPI.models import StateSave
from simulationAPI import jobs
from simulationAPI.models import Limit, SimulationJob, simulation
from simulationAPI.tasks import run_next_job

RC = '''RC
v1 in 0 pulse(0 5 0 1n 1n 1m 2m)
r1 in out 1k
c1 out 0 100n
.tran 10u 2m
.control
run
print all > data.txt
.endc
.end
'''
BENCH = 'module tb; initial begin $display("hi"); $finish; end endmodule'


class SimulationApiTests(APITestCase):
    def setUp(self):
        wake = patch('simulationAPI.jobs.wake_worker')
        wake.start()
        self.addCleanup(wake.stop)

    def upload(self, text=RC, url='/api/simulation/upload', **data):
        if isinstance(text, str):
            text = text.encode()
        return self.client.post(
            url, dict(data, file=SimpleUploadedFile('a.cir', text)))

    def status(self, response, kind='simulation'):
        task_id = response.data.get('task_id') or \
            response.data['details']['task_id']
        return self.client.get('/api/%s/status/%s' % (kind, task_id))

    def verilog(self, name='tb.v', content=BENCH, **data):
        return self.client.post('/api/verilog/upload', dict(
            data, testbench={'filename': name, 'content': content}),
            format='json')

    def test_spice_from_upload_to_result(self):
        response = self.upload()
        self.assertEqual(response.data['state'], 'PENDING')
        self.assertEqual(self.status(response).data['state'], 'PENDING')
        run_next_job()
        done = self.status(response)
        self.assertEqual(done.data['state'], 'SUCCESS')
        self.assertEqual(done.data['details']['graph'], 'true')

    def test_result_is_saved_without_anyone_polling(self):
        self.upload()
        run_next_job()
        self.assertEqual(simulation.objects.get().result['graph'], 'true')

    def test_waiting_jobs_say_how_many_are_ahead(self):
        first, second = self.upload(), self.upload()
        self.assertEqual(self.status(first).data['details'],
                         {'jobs_ahead': 0})
        self.assertEqual(self.status(second).data['details'],
                         {'jobs_ahead': 1})

    def test_a_flood_is_refused_and_leaves_nothing_behind(self):
        with override_settings(SIMULATION_MAX_QUEUED_PER_USER=1):
            self.upload()
            for response in (self.upload(), self.verilog()):
                self.assertEqual(response.status_code, 429)
                self.assertIn('too many', response.data['detail'])
        self.assertEqual(simulation.objects.count(), 1)
        self.assertEqual(SimulationJob.objects.count(), 1)

    def test_polling_does_not_write(self):
        response = self.upload()
        run_next_job()
        task_id = response.data['details']['task_id']
        with self.assertNumQueries(2):
            self.client.get('/api/simulation/status/%s' % task_id)
        with patch('simulationAPI.models.simulation.save') as save:
            self.status(response)
        save.assert_not_called()

    def test_failed_circuit_keeps_the_shape_clients_expect(self):
        response = self.upload(RC.replace('run\n', 'shell id\n'))
        run_next_job()
        data = self.status(response).data
        self.assertEqual(data['state'], 'SUCCESS')
        self.assertIn('fail', data['details'])
        self.assertIn('hints', data['details']['error_help'])

    def test_hdl_upload(self):
        response = self.upload(
            'module tb; reg a; initial begin $dumpfile("w.vcd"); $dumpvars;'
            ' a = 1; #1 $finish; end endmodule',
            '/api/simulation/hdl/upload', simulator='iverilog')
        run_next_job()
        self.assertEqual(self.status(response).data['details']['graph'],
                         'vcd')
        self.assertEqual(simulation.objects.get().simulation_type,
                         'IcarusVerilogSimulator')

    def test_verilog(self):
        response = self.verilog(sources=[])
        self.assertEqual(self.status(response, 'verilog').data['state'],
                         'PENDING')
        run_next_job()
        data = self.status(response, 'verilog').data
        self.assertEqual(data['state'], 'SUCCESS')
        self.assertIn('hi', data['details']['sim_output'])

    def test_bad_verilog_requests(self):
        for name in ('../x.v', '/etc/x.v', 'a/b.v', '-o'):
            self.assertEqual(self.verilog(name=name).status_code, 400)
        self.assertEqual(self.verilog(
            sources=[{'filename': '../a.v', 'content': 'x'}]).status_code,
            400)
        self.assertEqual(self.verilog(sources=['x']).status_code, 400)
        self.assertEqual(self.verilog(content='a\0b').status_code, 400)
        self.assertFalse(SimulationJob.objects.exists())

    def test_bad_uploads_leave_nothing_behind(self):
        self.assertEqual(
            self.client.post('/api/simulation/upload').status_code, 400)
        self.assertEqual(self.upload('a\0b').status_code, 400)
        self.assertEqual(
            self.upload(save_id=str(uuid4()), version='1',
                        branch='m').status_code, 404)
        self.assertEqual(self.upload(lti_id=999).status_code, 404)
        with override_settings(SIMULATION_MAX_SOURCE_BYTES=10):
            self.assertEqual(self.upload().status_code, 400)
        self.assertFalse(SimulationJob.objects.exists())
        self.assertFalse(simulation.objects.exists())

    def test_run_is_linked_to_owner_schematic_and_lti_session(self):
        user = get_user_model().objects.create_user('u', email='u@x.org')
        saved = StateSave.objects.create(
            owner=user, data_dump='<x/>', version='1', branch='master')
        session = ltiSession.objects.create()
        self.client.force_authenticate(user)
        self.upload(save_id=str(saved.save_id), version='1', branch='master',
                    lti_id=session.id, simulationType='Transient')
        record = simulation.objects.get()
        self.assertEqual((record.owner, record.schematic_id,
                          record.simulation_type),
                         (user, saved.id, 'Transient'))
        self.assertEqual(session.simulations.get(), record)
        self.assertEqual(SimulationJob.objects.get().submitter,
                         'user:%d' % user.id)

    def test_gallery_circuits_run_without_a_saved_schematic(self):
        self.assertEqual(self.upload(save_id='gallery12').status_code, 200)

    def test_anonymous_jobs_are_grouped_by_address(self):
        self.client.credentials(HTTP_X_REAL_IP='203.0.113.9')
        self.upload()
        self.assertEqual(SimulationJob.objects.get().submitter,
                         'ip:203.0.113.9')

    def test_time_limit(self):
        self.upload()
        Limit.objects.create(timeLimit=0)
        self.upload()
        Limit.objects.update(timeLimit=7)
        self.upload()
        self.assertEqual(
            list(SimulationJob.objects.order_by('created').values_list(
                'time_limit', flat=True)), [60, 60, 7])

    def test_unknown_job(self):
        response = self.client.get('/api/simulation/status/%s' % uuid4())
        self.assertEqual(response.status_code, 404)
        self.assertIn('fail', response.data['details'])

    def test_result_outlives_the_job(self):
        response = self.upload()
        run_next_job()
        SimulationJob.objects.all().delete()
        self.assertEqual(self.status(response).data['state'], 'SUCCESS')

    def test_waiting_browser_triggers_recovery(self):
        response = self.upload()
        jobs.claim_next()  # by a worker that then dies
        self.status(response)
        self.assertEqual(SimulationJob.objects.get().state, 'RUNNING')
        SimulationJob.objects.update(
            lease_expires=timezone.now() - timedelta(seconds=1))
        self.status(response)
        self.assertEqual(SimulationJob.objects.get().state, 'QUEUED')
        run_next_job()
        self.assertEqual(self.status(response).data['state'], 'SUCCESS')
