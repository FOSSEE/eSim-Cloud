# from django.core.files.base import File
from glob import escape
from http.client import responses
from django.http import JsonResponse
from numpy import save
import django_filters
from django_filters import rest_framework as filters
from .serializers import ArduinoModelSimulationDataSerializer,\
    StateSaveSerializer, SaveListSerializer, \
    GallerySerializer, PublicStateSaveSerializer
from .serializers import Base64ImageField
from rest_framework.fields import UUIDField
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import (
    AllowAny, BasePermission, IsAuthenticated, IsAuthenticatedOrReadOnly,
    SAFE_METHODS,
)
from rest_framework.parsers import FormParser, JSONParser
from rest_framework.views import APIView
from rest_framework.response import Response
# from rest_framework.generics import ListAPIView
from rest_framework import status
from drf_yasg.utils import swagger_auto_schema
from .models import ArduinoModelSimulationData, StateSave, Gallery
from workflowAPI.models import Permission
from publishAPI.models import Project
from ltiAPI.models import Submission
from rest_framework import viewsets
import uuid
from django.contrib.auth import get_user_model
import logging
import traceback
import json
import ast

logger = logging.getLogger(__name__)


class StateSaveView(APIView):
    '''
    API to save the state of project to db which can be loaded or shared later
    Note: this is different from SnapshotSave which stores images
    THIS WILL ESCAPE DOUBLE QUOTES
    '''

    # LTI students can submit a fresh circuit without a Django account.
    permission_classes = (AllowAny,)

    @swagger_auto_schema(request_body=StateSaveSerializer)
    def post(self, request, *args, **kwargs):
        logger.info('Got POST for state save ')
        data = request.data
        owner = request.user if request.user.is_authenticated else None
        save_id = data.get('save_id')
        project_id = data.get('project_id')
        if (save_id is not None or project_id) and owner is None:
            self.permission_denied(request)

        project = None
        if project_id:
            project = get_object_or_404(Project, project_id=project_id,
                                        author=owner)

        # A save_id identifies the entire circuit, across all branches.
        # Reject unknown, ownerless and mixed-owner IDs before any write.
        if save_id is not None:
            save_id = UUIDField().run_validation(save_id)
            circuit = StateSave.objects.filter(save_id=save_id)
            owners = circuit.values_list('owner_id', flat=True).distinct()
            if set(owners) != {owner.pk}:
                self.permission_denied(request)

            branch = circuit.filter(branch=data.get('branch'), owner=owner)
            saved = branch.filter(version=data.get('version')).first()
            duplicate = saved is None
            if duplicate:
                saved = branch.filter(data_dump=data.get('data_dump')).first()
            if saved is not None:
                serializer = StateSaveSerializer(data=data)
                serializer.is_valid(raise_exception=True)
                validated = serializer.validated_data
                if duplicate:
                    saved.name = validated.get('name')
                    saved.description = validated.get('description')
                else:
                    saved.data_dump = data['data_dump']
                    saved.base64_image = validated['base64_image']
                saved.save()
                response = StateSaveSerializer(saved).data
                if duplicate:
                    response['duplicate'] = True
                    response['owner'] = owner.username
                return Response(response)

        esim_libraries = None
        if data.get('esim_libraries'):
            esim_libraries = json.loads(data['esim_libraries'])
        img = Base64ImageField(max_length=None, use_url=True)
        filename, content = img.update(data['base64_image'])
        state_save = StateSave(
            data_dump=data.get('data_dump'),
            description=data.get('description'),
            name=data.get('name'),
            owner=owner,
            branch=data.get('branch'),
            version=data.get('version'),
            project=project,
            shared=project is not None,
            is_arduino=esim_libraries is None,
        )
        if save_id is not None:
            state_save.save_id = save_id
        state_save.base64_image.save(filename, content)
        if esim_libraries:
            state_save.esim_libraries.set(esim_libraries)
        return Response(StateSaveSerializer(state_save).data)


class CopyStateView(APIView):
    permission_classes = (IsAuthenticated,)
    parser_classes = (FormParser, JSONParser)

    def post(self, request, save_id, version, branch):
        if isinstance(save_id, uuid.UUID):
            # Check for permissions and sharing settings here
            try:
                saved_state = StateSave.objects.get(
                    save_id=save_id, branch=branch, version=version)
            except StateSave.DoesNotExist:
                return Response({'error': 'Does not Exist'},
                                status=status.HTTP_404_NOT_FOUND)
            if not saved_state.shared and saved_state.owner != request.user:
                self.permission_denied(request)
            copy_state = StateSave(name=saved_state.name,
                                   description=saved_state.description,
                                   data_dump=saved_state.data_dump,
                                   base64_image=saved_state.base64_image,
                                   is_arduino=saved_state.is_arduino,
                                   owner=self.request.user, branch='master',
                                   version=version)
            copy_state.save()
            copy_state.esim_libraries.set(saved_state.esim_libraries.all())
            copy_state.save()
            return Response(
                {"save_id": copy_state.save_id, "version": copy_state.version,
                 "branch": copy_state.branch})


class StateFetchUpdateView(APIView):
    """
    Returns Saved data for given save id ,
    Only user who saved the state can access / update it
    THIS WILL ESCAPE DOUBLE QUOTES

    """
    permission_classes = (IsAuthenticatedOrReadOnly,)
    parser_classes = (FormParser, JSONParser)
    methods = ['GET']

    @swagger_auto_schema(responses={200: StateSaveSerializer})
    def get(self, request, save_id, version, branch):

        if isinstance(save_id, uuid.UUID):
            # Check for permissions and sharing settings here
            try:
                saved_state = StateSave.objects.get(
                    save_id=save_id, version=version, branch=branch)
            except StateSave.DoesNotExist:
                return Response({'error': 'Does not Exist'},
                                status=status.HTTP_404_NOT_FOUND)
            # Verifies owner
            if self.request.user != saved_state.owner and not saved_state.shared:  # noqa
                print("Here")
                return Response({'error': 'not the owner and not shared'},
                                status=status.HTTP_401_UNAUTHORIZED)
            try:
                serialized = StateSaveSerializer(
                    saved_state, context={'request': request})
                User = get_user_model()
                try:
                    owner_name = User.objects.get(
                        id=serialized.data.get('owner'))
                    data = {}
                    data.update(serialized.data)
                    data['owner'] = owner_name.username
                except User.DoesNotExist:
                    data = {}
                    data.update(serialized.data)
                    data['owner'] = None
                return Response(data)
            except Exception:
                traceback.print_exc()
                return Response({'error': 'Not Able To Serialize'},
                                status=status.HTTP_400_BAD_REQUEST)
        else:
            return Response({'error': 'Invalid sharing state'},
                            status=status.HTTP_400_BAD_REQUEST)

    @swagger_auto_schema(responses={200: StateSaveSerializer})
    def post(self, request, save_id, version=None, branch=None):
        if isinstance(save_id, uuid.UUID):
            # Check for permissions and sharing settings here
            try:
                if version and branch:
                    saved_state = StateSave.objects.get(save_id=save_id, version=version, branch=branch)
                else:
                    saved_state = StateSave.objects.filter(save_id=save_id).first()
                    if not saved_state:
                        raise StateSave.DoesNotExist
            except StateSave.DoesNotExist:
                return Response({'error': 'Does not Exist'},
                                status=status.HTTP_404_NOT_FOUND)

            # Verifies owner
            if self.request.user != saved_state.owner:  # noqa
                self.permission_denied(request)

            if not any(k in request.data for k in ['data_dump', 'shared', 'name', 'description', 'pinned', 'base64_image', 'esim_libraries']):
                return Response({'error': 'not a valid PUT request'},
                                status=status.HTTP_406_NOT_ACCEPTABLE)

            try:
                # if data dump, shared,name and description needs to be updated
                if 'data_dump' in request.data:
                    saved_state.data_dump = request.data['data_dump']
                if 'shared' in request.data:
                    saved_state.shared = bool(request.data['shared'])
                if 'name' in request.data:
                    saved_state.name = request.data['name']
                if 'description' in request.data:
                    saved_state.description = request.data['description']
                if 'pinned' in request.data:
                    saved_state.pinned = bool(request.data['pinned'])
                # if thumbnail needs to be updated
                if 'base64_image' in request.data:
                    img = Base64ImageField(max_length=None, use_url=True)
                    filename, content = img.update(
                        request.data['base64_image'])
                    saved_state.base64_image.save(filename, content)
                if 'esim_libraries' in request.data:
                    esim_libraries = json.loads(
                        request.data.get('esim_libraries'))
                    saved_state.esim_libraries.set(esim_libraries)
                saved_state.save()
                serialized = SaveListSerializer(saved_state)
                return Response(serialized.data)
            except Exception:
                return Response(status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        else:
            return Response({'error': 'Invalid sharing state'},
                            status=status.HTTP_400_BAD_REQUEST)

    @swagger_auto_schema(responses={200: StateSaveSerializer})
    def delete(self, request, save_id, version, branch):
        if isinstance(save_id, uuid.UUID):
            try:
                saved_state = StateSave.objects.get(
                    save_id=save_id, version=version, branch=branch,
                    owner=self.request.user)
            except StateSave.DoesNotExist:
                return Response({'error': 'Does not Exist'},
                                status=status.HTTP_404_NOT_FOUND)
            # Verifies owner
            if (saved_state.project is None) or \
                    (saved_state.project is not None and
                     (saved_state.project.active_branch != branch or
                      saved_state.project.active_version != version)) or \
                    (saved_state.project is not None and
                     Permission.objects.filter(
                         role__in=self.request.user.groups.all(),
                         del_own_states=saved_state.project.state).exists()):
                pass
            else:
                return Response(status=status.HTTP_400_BAD_REQUEST)
            saved_state.delete()
            return Response({'done': True})
        else:
            return Response({'error': 'Invalid sharing state'},
                            status=status.HTTP_400_BAD_REQUEST)


class StateShareView(APIView):
    """
    Enables sharing for the given saved state
    Note: Only authorized user can do this

    """
    permission_classes = (IsAuthenticated,)
    methods = ['GET']

    @swagger_auto_schema(responses={200: StateSaveSerializer})
    def post(self, request, save_id, sharing, version, branch):

        if isinstance(save_id, uuid.UUID):
            # Check for permissions and sharing settings here
            try:
                saved_state = StateSave.objects.get(
                    save_id=save_id, version=version, branch=branch)
            except StateSave.DoesNotExist:
                return Response({'error': 'Does not Exist'},
                                status=status.HTTP_404_NOT_FOUND)

            # Verifies owner
            if self.request.user != saved_state.owner:  # noqa
                self.permission_denied(request)
            try:
                if sharing == 'on':
                    saved_state.shared = True
                elif sharing == 'off':
                    saved_state.shared = False
                else:
                    return Response({'error': 'Invalid sharing state'},
                                    status=status.HTTP_400_BAD_REQUEST)
                saved_state.save()
                serialized = StateSaveSerializer(saved_state)
                return Response(serialized.data)
            except Exception:
                return Response(serialized.error)
        else:
            return Response({'error': 'Invalid sharing state'},
                            status=status.HTTP_400_BAD_REQUEST)


class UserSavesView(APIView):
    """
    Returns Saved data for given username,
    Only user who saved the state can access it
    THIS WILL ESCAPE DOUBLE QUOTES

    """
    permission_classes = (IsAuthenticated,)
    parser_classes = (FormParser, JSONParser)
    methods = ['GET']

    @swagger_auto_schema(responses={200: StateSaveSerializer})
    def get(self, request):
        # Step 1: deduplicate by save_id (PostgreSQL DISTINCT ON requires
        # save_id to be the leading ORDER BY column for the distinct clause).
        # Pick the most recent row per save_id first.
        deduplicated_ids = StateSave.objects.filter(
            owner=self.request.user, is_arduino=False).order_by(
            "save_id", "-save_time").distinct("save_id").values_list(
            'id', flat=True)
        # Step 2: re-fetch those rows and apply the dashboard sort:
        # pinned=True first, then most-recently-saved.
        saved_state = StateSave.objects.filter(
            id__in=deduplicated_ids).order_by("-pinned", "-save_time")
        # Uncomment this if submissions are not required at the dashboard
        # submissions = Submission.objects.filter(student=self.request.user)
        # for submission in submissions:
        #     saved_state = saved_state.exclude(save_id=submission.schematic.save_id)  # noqa
        try:
            serialized = StateSaveSerializer(saved_state, many=True)
            return Response(serialized.data)
        except Exception:
            return Response(status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class ArduinoSaveList(APIView):
    """
    List of Arduino Projects
    """
    permission_classes = (IsAuthenticated,)
    parser_classes = (FormParser, JSONParser)
    methods = ['GET']

    @swagger_auto_schema(responses={200: StateSaveSerializer})
    def get(self, request):
        saved_state = StateSave.objects.filter(
            owner=self.request.user, is_arduino=True).order_by('-save_time')
        try:
            serialized = SaveListSerializer(
                saved_state, many=True, context={'request': request})
            return Response(serialized.data)
        except Exception:
            return Response(status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class SaveSearchFilterSet(django_filters.FilterSet):
    class Meta:
        model = StateSave
        fields = {
            'name': ['icontains'],
            'description': ['icontains'],
            'save_time': ['icontains'],
            'create_time': ['icontains'],
            'is_arduino': ['exact']
        }


class SaveSearchViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Search Project
    """

    def get_queryset(self):
        queryset = StateSave.objects.filter(
            owner=self.request.user).order_by('-save_time')
        return queryset

    serializer_class = SaveListSerializer
    filter_backends = (filters.DjangoFilterBackend,)
    filterset_class = SaveSearchFilterSet


class StateSaveAllVersions(APIView):
    serializer_class = SaveListSerializer
    permission_classes = (IsAuthenticated,)

    @swagger_auto_schema(responses={200: SaveListSerializer})
    def get(self, request, save_id):
        queryset = StateSave.objects.filter(
            owner=self.request.user, save_id=save_id)
        try:
            serialized = SaveListSerializer(
                queryset, many=True, context={'request': request})
            return Response(serialized.data)
        except Exception:
            return Response(status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class GetStateSpecificVersion(APIView):
    serializer_class = StateSaveSerializer
    permission_classes = (IsAuthenticated,)

    @swagger_auto_schema(responses={200: StateSaveSerializer})
    def get(self, request, save_id, version, branch):
        queryset = StateSave.objects.get(
            save_id=save_id, version=version, owner=self.request.user,
            branch=branch)
        try:
            serialized = StateSaveSerializer(
                queryset)
            return Response(serialized.data)
        except Exception:
            return Response(status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def delete(self, request, save_id, version, branch):
        try:
            queryset = StateSave.objects.get(
                save_id=save_id, version=version, owner=self.request.user,
                branch=branch)
            queryset.delete()
            return Response(data=None, status=status.HTTP_204_NO_CONTENT)
        except StateSave.DoesNotExist:
            return Response({"error": "Circuit not found"},
                            status=status.HTTP_404_NOT_FOUND)


class DeleteBranch(APIView):
    permission_classes = (IsAuthenticated,)

    def delete(self, request, save_id, branch):
        queryset = StateSave.objects.filter(
            save_id=save_id, branch=branch, owner=request.user)
        if not queryset.exists():
            return Response({"error": "circuit not found"},
                            status=status.HTTP_404_NOT_FOUND)
        if queryset.filter(project__active_branch=branch).exists():
            return Response(status=status.HTTP_400_BAD_REQUEST)
        queryset.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DeleteCircuit(APIView):

    permission_classes = (IsAuthenticated,)

    def delete(self, request, save_id):
        try:
            queryset = StateSave.objects.filter(
                save_id=save_id,
                owner=self.request.user
            )
            if not queryset.exists():
                return Response({"error": "circuit not found"},
                                status=status.HTTP_404_NOT_FOUND)
            queryset.delete()
            return Response(data=None, status=status.HTTP_204_NO_CONTENT)
        except Exception as e:
            return Response({"error": str(e)},
                            status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class GalleryView(APIView):
    """
    Esim Gallery

    """
    permission_classes = (AllowAny,)
    parser_classes = (FormParser, JSONParser)
    methods = ['GET']

    @swagger_auto_schema(responses={200: GallerySerializer})
    def get(self, request):
        if (request.GET.get("is_arduino") == "true"):
            galleryset = Gallery.objects.filter(is_arduino=True)
        else:
            galleryset = Gallery.objects.filter(is_arduino=False)
        try:
            serialized = GallerySerializer(galleryset, many=True)
            return Response(serialized.data)
        except Exception:
            return Response(status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class GalleryStaffOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return request.user.is_authenticated and request.user.groups.filter(
            customgroup__is_type_staff=True).exists()


class GalleryFetchSaveDeleteView(APIView):

    """
    Returns Saved data for given save id,
    Only staff can add / delete it
    THIS WILL ESCAPE DOUBLE QUOTES

    """
    permission_classes = (GalleryStaffOrReadOnly,)
    parser_classes = (FormParser, JSONParser)

    @swagger_auto_schema(responses={200: GallerySerializer})
    def get(self, request, save_id):

        try:
            saved_state = Gallery.objects.get(
                save_id=save_id)
        except Gallery.DoesNotExist:
            return Response({'error': 'Does not Exist'},
                            status=status.HTTP_404_NOT_FOUND)
        try:
            serialized = GallerySerializer(
                saved_state, context={'request': request})
            data = {}
            data.update(serialized.data)
            return Response(data)
        except Exception:
            traceback.print_exc()
            return Response({'error': 'Not Able To Serialize'},
                            status=status.HTTP_400_BAD_REQUEST)

    @swagger_auto_schema(responses={200: GallerySerializer})
    def post(self, request, save_id):

        saved_state = Gallery()
        if not (request.data['data_dump'] and request.data['media'] and
                request.data['save_id']):
            return Response({'error': 'not a valid POST request'},
                            status=status.HTTP_406_NOT_ACCEPTABLE)

        # saves to gallery
        try:
            if 'save_id' in request.data:
                saved_state.save_id = request.data['save_id']
            if 'is_arduino' in request.data:
                saved_state.is_arduino = request.data['is_arduino']
            if 'data_dump' in request.data:
                saved_state.data_dump = request.data['data_dump']
            if 'shared' in request.data:
                saved_state.shared = bool(request.data['shared'])
            if 'name' in request.data:
                saved_state.name = request.data['name']
            if 'description' in request.data:
                saved_state.description = request.data['description']
            if 'media' in request.data:
                img = Base64ImageField(max_length=None, use_url=True)
                filename, content = img.update(
                    request.data['media'])
                saved_state.media.save(filename, content)
            if 'esim_libraries' in request.data:
                esim_libraries = json.loads(
                    request.data.get('esim_libraries'))
                saved_state.esim_libraries.set(esim_libraries)
            saved_state.save()
            serialized = GallerySerializer(saved_state)
            return Response(serialized.data)
        except Exception:
            return Response(status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @swagger_auto_schema(responses={200: GallerySerializer})
    def delete(self, request, save_id):
        saved_state = get_object_or_404(Gallery, save_id=save_id)
        saved_state.delete()
        return Response({'done': True})


class ArduinoModelSimulationDataView(APIView):
    """
    Simulation Data from Arduino
    """

    permission_classes = (AllowAny,)
    methods = ['GET', 'POST']

    @swagger_auto_schema(request_body=ArduinoModelSimulationDataSerializer)
    def post(self, request, save_id):
        try:
            circuit = StateSave.objects.get(id=save_id)
        except StateSave.DoesNotExist:
            return Response({"error": "Circuit not found"},
                            status=status.HTTP_404_NOT_FOUND)
        if(not(len(request.data))):
            return Response({"error": "Simulation data not passed"},
                            status=status.HTTP_400_BAD_REQUEST)
        print(request.data)
        try:
            ArduinoModelSimulationData(save_id=circuit,
                                       result=str(request.data)).save()
        except Exception as e:
            return Response(status=500)
        else:
            return Response(status=200)

    def get(self, request, save_id, version, branch):
        try:
            circuit = StateSave.objects.get(
                save_id=save_id,
                version=version,
                branch=branch
                )
        except StateSave.DoesNotExist:
            return Response({"error": "Circuit not found"},
                            status=status.HTTP_404_NOT_FOUND)
        try:
            queryset = ArduinoModelSimulationData.objects.filter(
                save_id=circuit.id)
            serial = ArduinoModelSimulationDataSerializer(queryset, many=True)
            return Response(serial.data, status=200)
        except Exception as e:
            print(e)
            return Response({"error": "No simulation data found"},
                            status=status.HTTP_404_NOT_FOUND)

class SharedCircuitView(APIView):
    permission_classes = (AllowAny,)
    methods = ['GET']

    @swagger_auto_schema(responses={200: StateSaveSerializer})
    def get(self, request, save_id, version, branch):
        from uuid import UUID
        try:
            UUID(save_id)
        except (ValueError, AttributeError):
            return Response({'error': 'Circuit not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            saved_state = StateSave.objects.get(
                save_id=save_id, version=version, branch=branch)
        except StateSave.DoesNotExist:
            return Response({'error': 'Circuit not found.'}, status=status.HTTP_404_NOT_FOUND)

        if not saved_state.shared:
            return Response({'error': 'This circuit is not shared.'}, status=status.HTTP_403_FORBIDDEN)
        
        serialized = PublicStateSaveSerializer(saved_state, context={'request': request})
        return Response(serialized.data)


class SetCircuitSharedView(APIView):
    permission_classes = (IsAuthenticated,)
    methods = ['PATCH']

    @swagger_auto_schema(responses={200: StateSaveSerializer})
    def patch(self, request, save_id, version, branch):
        from uuid import UUID
        try:
            UUID(save_id)
        except (ValueError, AttributeError):
            return Response({'error': 'Circuit not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            saved_state = StateSave.objects.get(
                save_id=save_id, version=version, branch=branch)
        except StateSave.DoesNotExist:
            return Response({'error': 'Circuit not found.'}, status=status.HTTP_404_NOT_FOUND)

        if request.user != saved_state.owner:
            return Response({'error': 'Forbidden'}, status=status.HTTP_403_FORBIDDEN)

        if 'shared' in request.data:
            saved_state.shared = bool(request.data['shared'])
            saved_state.save()
            
        serialized = StateSaveSerializer(saved_state, context={'request': request})
        return Response(serialized.data)
