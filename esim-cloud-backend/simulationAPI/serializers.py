from rest_framework import serializers
from simulationAPI.models import spiceFile, Task, simulation
from saveAPI.serializers import SaveListSerializer


class FileSerializer(serializers.ModelSerializer):
    class Meta:
        model = spiceFile
        fields = ('file', 'upload_time', 'file_id', 'task')


class TaskSerializer(serializers.HyperlinkedModelSerializer):
    # user = serializers.ReadOnlyField(source='user.username')
    file = FileSerializer(many=True, read_only=True)

    class Meta:
        model = Task
        fields = ('task_id', 'task_time', 'file')


class simulationSerializer(serializers.ModelSerializer):
    schematic = SaveListSerializer(many=False)

    class Meta:
        model = simulation
        fields = '__all__'


class simulationSaveSerializer(serializers.ModelSerializer):
    class Meta:
        model = simulation
        fields = '__all__'
