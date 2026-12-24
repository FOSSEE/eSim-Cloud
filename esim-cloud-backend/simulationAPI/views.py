from simulationAPI.serializers import TaskSerializer, \
    simulationSerializer, simulationSaveSerializer
from simulationAPI import jobs
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.conf import settings
from rest_framework.exceptions import Throttled, ValidationError
from rest_framework.generics import get_object_or_404
from django.db import transaction
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi
from saveAPI.models import StateSave
from .models import Limit, SimulationJob, Task, simulation
from ltiAPI.models import ltiSession
import re
import logging


logger = logging.getLogger(__name__)

# Shared drf-yasg pieces -----------------------------------------------------

TASK_STATE_RESPONSE = openapi.Schema(
    type=openapi.TYPE_OBJECT,
    properties={
        'state': openapi.Schema(
            type=openapi.TYPE_STRING,
            description='Celery task state '
                        '(PENDING / STARTED / PROGRESS / SUCCESS / FAILURE)'),
        'details': openapi.Schema(
            type=openapi.TYPE_OBJECT,
            description='Task metadata on submit; parsed simulation output '
                        'once the task reaches SUCCESS'),
    })

SIM_HISTORY_RESPONSE = openapi.Response(
    description='List of stored simulation runs (netlist, result JSON, '
                'simulation_type, timestamps) for the requested schematic',
)


def submitter(request):
    """Whose turn a job counts against when workers share out their time."""
    if request.user.is_authenticated:
        return 'user:%s' % request.user.pk
    # nginx sets X-Real-IP and overwrites whatever the client sent
    address = request.META.get('HTTP_X_REAL_IP') or \
        request.META.get('REMOTE_ADDR', '')
    return ('ip:%s' % address)[:100]


def time_limit():
    """Seconds one job may run. The admin page can override the default."""
    limit = Limit.objects.first()
    if limit and limit.timeLimit > 0:
        return limit.timeLimit
    return settings.SIMULATION_TIME_LIMIT


def uploaded_source(request):
    upload = request.FILES.get('file')
    if upload is None:
        raise ValidationError({'file': ['No file was submitted.']})
    if upload.size > settings.SIMULATION_MAX_SOURCE_BYTES:
        raise ValidationError({'file': ['The file is too large.']})
    source = upload.read().decode('utf-8', errors='replace')
    if '\0' in source:
        raise ValidationError({'file': ['The file is not a text file.']})
    return source


def queue_job(request, kind, payload, task_id=None):
    try:
        return jobs.submit(kind, payload, submitter(request), time_limit(),
                           task_id=task_id)
    except jobs.QueueFull:
        raise Throttled(detail='You have too many simulations waiting. '
                               'Try again when some of them have finished.')


def submit_upload(request, kind, payload, default_sim_type):
    """Record the run in the user's history and queue it, or do neither."""
    data = request.data
    schematic = None
    save_id = data.get('save_id')
    if save_id and 'gallery' not in save_id:
        schematic = get_object_or_404(
            StateSave, save_id=save_id, version=data.get('version'),
            branch=data.get('branch'))
    lti_session = None
    if data.get('lti_id'):
        lti_session = get_object_or_404(ltiSession, id=data['lti_id'])

    with transaction.atomic():
        task = Task.objects.create()
        serialized = simulationSaveSerializer(data={
            'task': task.task_id, 'netlist': payload['source'],
            'owner': request.user.id,
            'simulation_type': data.get('simulationType') or default_sim_type,
            'schematic': schematic.id if schematic else None})
        serialized.is_valid(raise_exception=True)
        record = serialized.save()
        if lti_session:
            lti_session.simulations.add(record)
        queue_job(request, kind, payload, task_id=task.task_id)
    return Response({'state': 'PENDING', 'details': TaskSerializer(task).data})


# Clients were written against Celery's state names
CLIENT_STATES = {
    SimulationJob.QUEUED: 'PENDING',
    SimulationJob.RUNNING: 'PROGRESS',
    SimulationJob.SUCCEEDED: 'SUCCESS',
    SimulationJob.FAILED: 'FAILURE',
}


def job_status(task_id):
    """Status response for one job. Never changes a finished job."""
    job = SimulationJob.objects.filter(task_id=task_id).first()
    if job is None:
        # Finished long ago, or run before jobs were stored
        result = simulation.objects.filter(
            task_id=task_id).values_list('result', flat=True).first()
        if result is None:
            return Response(
                {'state': 'FAILURE', 'details': jobs.failure_result(
                    None, 'This simulation is unknown or has expired.')},
                status=status.HTTP_404_NOT_FOUND)
        return Response({'state': 'SUCCESS', 'details': result})

    details = None
    if job.state == SimulationJob.RUNNING:
        jobs.recover_if_stuck(job)
        details = {'current_process': 'Running the simulation'}
    elif job.state == SimulationJob.QUEUED:
        details = {'jobs_ahead': jobs.jobs_ahead(job)}
    else:
        details = job.result
        if details is None:
            details = simulation.objects.filter(
                task_id=task_id).values_list('result', flat=True).first()
    return Response({'state': CLIENT_STATES[job.state], 'details': details})


class NetlistUploader(APIView):
    '''
    API for NetlistUpload

    Requires a multipart/form-data  POST Request with netlist file in the
    'file' parameter
    '''
    permission_classes = (AllowAny,)
    parser_classes = (MultiPartParser, FormParser,)

    @swagger_auto_schema(
        tags=['Simulation (ngspice)'],
        operation_summary='Upload a SPICE netlist for simulation',
        operation_description=(
            'Queues an **ngspice** run on a Celery worker and returns a '
            '`task_id`. Poll `GET /api/simulation/status/{task_id}` until '
            'the task state is `SUCCESS`; the parsed waveform/operating-'
            'point data is returned in `details`.\n\n'
            'The netlist must contain a ground node (node 0) and an '
            'analysis directive (`.tran`, `.ac`, `.dc` or `.op`).'),
        manual_parameters=[
            openapi.Parameter(
                'file', openapi.IN_FORM, type=openapi.TYPE_FILE,
                required=True, description='SPICE netlist (.cir/.net) file'),
            openapi.Parameter(
                'simulationType', openapi.IN_FORM,
                type=openapi.TYPE_STRING, required=False,
                description='Label stored in simulation history '
                            '(default: NgSpiceSimulator)'),
            openapi.Parameter(
                'save_id', openapi.IN_FORM, type=openapi.TYPE_STRING,
                required=False,
                description='UUID of a saved schematic to attach this run '
                            'to (with version + branch)'),
            openapi.Parameter(
                'version', openapi.IN_FORM, type=openapi.TYPE_STRING,
                required=False, description='Schematic version id'),
            openapi.Parameter(
                'branch', openapi.IN_FORM, type=openapi.TYPE_STRING,
                required=False, description='Schematic branch name'),
            openapi.Parameter(
                'lti_id', openapi.IN_FORM, type=openapi.TYPE_INTEGER,
                required=False,
                description='LTI session id to record this run against'),
        ],
        responses={
            200: openapi.Response('Task queued', TASK_STATE_RESPONSE),
            400: 'Invalid upload (missing/oversized file)',
        })
    def post(self, request, *args, **kwargs):
        logger.info('Got POST for netlist upload')
        return submit_upload(
            request, SimulationJob.SPICE,
            {'source': uploaded_source(request)}, 'NgSpiceSimulator')


class HDLUploader(APIView):
    '''
    API for HDL source upload (Icarus Verilog / GHDL logic simulation).

    multipart/form-data POST:
      file          — HDL source file (Verilog testbench or VHDL file)
      simulator     — 'iverilog' | 'ghdl'
      stop_time     — optional GHDL --stop-time value (e.g. '1000ns')
      simulationType— stored in history ('IcarusVerilogSimulator' /
                      'GhdlSimulator'), defaults from simulator field

    Poll simulation/status/<task_id> for the parsed VCD payload.
    '''
    permission_classes = (AllowAny,)
    parser_classes = (MultiPartParser, FormParser,)

    @swagger_auto_schema(
        tags=['Simulation (ngspice)'],
        operation_summary='Upload an HDL file (Verilog/VHDL) for simulation',
        operation_description=(
            'Queues a digital logic simulation using **Icarus Verilog** or '
            '**GHDL/NVC** and returns a `task_id`. Poll '
            '`GET /api/simulation/status/{task_id}`; on `SUCCESS` the '
            '`details` field carries the parsed VCD waveform payload.'),
        manual_parameters=[
            openapi.Parameter(
                'file', openapi.IN_FORM, type=openapi.TYPE_FILE,
                required=True,
                description='HDL source: Verilog testbench (.v) or VHDL '
                            'file (.vhd)'),
            openapi.Parameter(
                'simulator', openapi.IN_FORM, type=openapi.TYPE_STRING,
                required=False, enum=['iverilog', 'ghdl'],
                description='Simulator backend (default: iverilog)'),
            openapi.Parameter(
                'stop_time', openapi.IN_FORM, type=openapi.TYPE_STRING,
                required=False,
                description='GHDL only: --stop-time value, e.g. "1000ns" '
                            '(pattern: <int><fs|ps|ns|us|ms|sec>)'),
            openapi.Parameter(
                'simulationType', openapi.IN_FORM, type=openapi.TYPE_STRING,
                required=False,
                description='History label; defaults to '
                            'IcarusVerilogSimulator / GhdlSimulator'),
        ],
        responses={
            200: openapi.Response('Task queued', TASK_STATE_RESPONSE),
            400: 'Bad simulator name, bad stop_time format or invalid file',
        })
    def post(self, request, *args, **kwargs):
        logger.info('Got POST for HDL upload')
        simulator = request.data.get('simulator', 'iverilog')
        if simulator not in ('iverilog', 'ghdl'):
            return Response({'error': 'simulator must be iverilog or ghdl'},
                            status=status.HTTP_400_BAD_REQUEST)
        stop_time = request.data.get('stop_time', None)
        if stop_time and not re.match(r'^\d+\s*(fs|ps|ns|us|ms|sec)$',
                                      stop_time):
            return Response(
                {'error': 'stop_time must look like "1000ns"'},
                status=status.HTTP_400_BAD_REQUEST)

        return submit_upload(
            request, SimulationJob.HDL,
            {'source': uploaded_source(request), 'simulator': simulator,
             'stop_time': stop_time},
            'IcarusVerilogSimulator' if simulator == 'iverilog'
            else 'GhdlSimulator')


class CeleryResultView(APIView):
    """

    Returns Simulation results for 'task_id' provided after
    uploading the netlist
    /api/task/<uuid>

    """
    permission_classes = (AllowAny,)
    methods = ['GET']

    @swagger_auto_schema(
        tags=['Simulation (ngspice)'],
        operation_summary='Poll simulation task status / fetch results',
        operation_description=(
            'Returns the Celery state for a `task_id` obtained from any of '
            'the upload endpoints. While running, `state` is `PENDING` / '
            '`STARTED` / `PROGRESS`. On `SUCCESS`, `details` contains the '
            'parsed simulation output (graph points or VCD data); on '
            'simulation errors it contains `fail` and `error_help` keys.'),
        responses={
            200: openapi.Response('Task state', TASK_STATE_RESPONSE),
            400: 'Invalid uuid format',
        })
    def get(self, request, task_id):
        return job_status(task_id)


class SimulationResults(APIView):
    permission_classes = (IsAuthenticated, )

    @swagger_auto_schema(
        tags=['Simulation (ngspice)'],
        operation_summary='Simulation history for a saved schematic',
        operation_description=(
            'Lists all simulation runs the authenticated user executed '
            'against a given schematic (`save_id` + `version` + `branch`). '
            'Requires `Authorization: Token <auth_token>`.'),
        responses={200: SIM_HISTORY_RESPONSE, 401: 'Not authenticated'})
    def get(self, request, save_id, sim, version, branch):
        if sim is None:
            sims = simulation.objects.filter(
                owner=self.request.user, schematic__save_id=save_id,
                schematic__version=version, schematic__branch=branch
            )
        else:
            sims = simulation.objects.filter(
                owner=self.request.user, schematic__save_id=save_id,
                schematic__version=version, schematic__branch=branch
            )
        serialized = simulationSerializer(sims, many=True)
        return Response(serialized.data, status=status.HTTP_200_OK)


class SimulationResultsForLTI(APIView):
    permission_classes = (IsAuthenticated, )

    @swagger_auto_schema(
        tags=['Simulation (ngspice)'],
        operation_summary='Simulation history for an LTI schematic',
        operation_description=(
            'Same as the schematic history endpoint but scoped for LTI '
            '(LMS) sessions: matches on `save_id` only, ignoring '
            'version/branch. Requires token auth.'),
        responses={200: SIM_HISTORY_RESPONSE, 401: 'Not authenticated'})
    def get(self, request, save_id, sim, version, branch):
        if sim is None:
            sims = simulation.objects.filter(
                owner=self.request.user, schematic__save_id=save_id
            )
        else:
            sims = simulation.objects.filter(
                owner=self.request.user, schematic__save_id=save_id
            )
        serialized = simulationSerializer(sims, many=True)
        return Response(serialized.data, status=status.HTTP_200_OK)


class SimulationResultsFromSimulator(APIView):
    permission_classes = (IsAuthenticated, )

    @swagger_auto_schema(
        tags=['Simulation (ngspice)'],
        operation_summary='Simulation history filtered by simulator type',
        operation_description=(
            'Lists all of the authenticated user\'s simulation runs for a '
            'given simulator label, e.g. `NgSpiceSimulator`, '
            '`IcarusVerilogSimulator`, `GhdlSimulator`.'),
        responses={200: SIM_HISTORY_RESPONSE, 401: 'Not authenticated'})
    def get(self, request, sim):
        sims = simulation.objects.filter(
            owner=self.request.user, simulation_type=sim)
        serialized = simulationSerializer(sims, many=True)
        return Response(serialized.data, status=status.HTTP_200_OK)


class GetLTISimResults(APIView):
    permission_classes = (AllowAny, )

    @swagger_auto_schema(
        tags=['Simulation (ngspice)'],
        operation_summary='Simulation runs recorded in an LTI session',
        operation_description=(
            'Returns every simulation attached to the given LTI session id '
            '(used by LMS instructors to inspect student attempts).'),
        responses={200: SIM_HISTORY_RESPONSE, 404: 'LTI session not found'})
    def get(self, request, lti_id):
        try:
            session = ltiSession.objects.get(id=lti_id)
            serialized = simulationSerializer(
                session.simulations.all(), many=True)
            return Response(serialized.data, status=status.HTTP_200_OK)
        except ltiSession.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)
