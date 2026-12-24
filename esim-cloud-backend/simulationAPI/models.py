from django.db import models
from django.contrib.postgres.fields import JSONField
from django.core.files.storage import FileSystemStorage
from django.contrib.auth import get_user_model
from django.conf import settings
from django.contrib.auth import get_user_model
import uuid
from django.utils import timezone
from saveAPI.models import StateSave


class Task(models.Model):
    # User details for auth to be stored along with task.
    # user = models.ForeignKey(User, on_delete=models.CASCADE)

    task_time = models.DateTimeField(auto_now=True, db_index=True)
    task_id = models.UUIDField(
        primary_key=True, default=uuid.uuid4, editable=False)

    def save(self, *args, **kwargs):
        super(Task, self).save(*args, **kwargs)


class spiceFile(models.Model):

    file_id = models.UUIDField(
        primary_key=True, default=uuid.uuid4, editable=False)
    file = models.FileField(
        storage=FileSystemStorage(location=settings.MEDIA_ROOT))
    upload_time = models.DateTimeField(auto_now=True, db_index=True)

    # User details for auth to be stored along with task.
    # owner = models.ForeignKey('auth.User')
    task = models.ForeignKey(
        Task, on_delete=models.CASCADE, related_name='file')

    def save(self, *args, **kwargs):
        super(spiceFile, self).save(*args, **kwargs)


class runtimeStat(models.Model):
    """
    Stored number of simulations which fall under and between
    each second and the last. For e.g. if a simulation take 0.5s
    to execute then qty field of the row with with exec_time=1
    will increase by 1 (simulations)
    """
    exec_time = models.IntegerField(primary_key=True)
    qty = models.IntegerField(default=0)

    def __str__(self):
        return str(self.exec_time)

    def save(self, *args, **kwargs):
        super(runtimeStat, self).save(*args, **kwargs)


class Limit(models.Model):
    timeLimit = models.IntegerField()

    def __str__(self):
        return str(self.timeLimit)


class simulation(models.Model):
    simulation_type = models.CharField(
        max_length=30, null=True, blank=True)
    task = models.ForeignKey(to=Task, on_delete=models.CASCADE)
    simulation_time = models.DateTimeField(auto_now_add=True)
    schematic = models.ForeignKey(
        to=StateSave, on_delete=models.CASCADE, null=True, blank=True)
    owner = models.ForeignKey(
        to=get_user_model(), null=True, on_delete=models.CASCADE)
    netlist = models.TextField()
    result = JSONField(null=True, blank=True)


class SimulationJob(models.Model):
    """
    One simulation request and its place in the queue.

    This row is the only authority on a job. Broker messages just wake a
    worker up, so losing or repeating one is harmless. See jobs.py.
    """
    QUEUED, RUNNING = 'QUEUED', 'RUNNING'
    SUCCEEDED, FAILED = 'SUCCEEDED', 'FAILED'
    STATES = [(state, state.title())
              for state in (QUEUED, RUNNING, SUCCEEDED, FAILED)]
    SPICE, HDL, VERILOG = 'spice', 'hdl', 'verilog'
    KINDS = [(kind, kind) for kind in (SPICE, HDL, VERILOG)]

    task_id = models.UUIDField(primary_key=True, default=uuid.uuid4,
                               editable=False)
    kind = models.CharField(max_length=10, choices=KINDS)
    payload = JSONField()
    # Whose turn this counts against, e.g. "user:12" or "ip:10.0.0.7"
    submitter = models.CharField(max_length=100)
    time_limit = models.PositiveIntegerField()
    state = models.CharField(max_length=10, choices=STATES, default=QUEUED)
    # Goes up with every claim. A worker may only write with the number it
    # was given, so a worker presumed dead cannot overwrite its successor.
    attempt = models.PositiveIntegerField(default=0)
    lease_expires = models.DateTimeField(null=True)
    created = models.DateTimeField(default=timezone.now)
    started = models.DateTimeField(null=True)
    finished = models.DateTimeField(null=True)
    # Null when the result is stored on the user's simulation record
    result = JSONField(null=True)

    class Meta:
        indexes = [
            models.Index(fields=['state', 'created'],
                         name='simjob_state_created'),
        ]
