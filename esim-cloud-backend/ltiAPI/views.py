from urllib.parse import urlencode

from .serializers import consumerSerializer, consumerResponseSerializer, \
    SubmissionSerializer, GetSubmissionsSerializer, consumerExistsSerializer, \
    ArduinoConsumerSerializer, ArduinoConsumerResponseSerializer, \
    GetArduinoSubmissionsSerializer, ArduinoLTISimulationDataSerializer
from .utils import consumer_credentials, get_reverse
from .models import ltiSession, lticonsumer, Submission, ArduinLTIConsumer, \
    ArduinoLTISession, ArduinoSubmission, ArduinoLTISimData
from saveAPI.models import StateSave
from drf_yasg.utils import swagger_auto_schema
from django.conf import settings
from saveAPI.serializers import StateSaveSerializer
from django.views import View
from rest_framework import status
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django.db.models import F, Q
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import render
from pylti.common import LTIException, verify_request_common
from .process_submission import arduino_eval, process_submission
from .tasks import send_grade_passback, send_arduino_grade_passback


def denied(r):
    return render(r, 'ltiAPI/denied.html')


class OwnerView(APIView):
    permission_classes = (IsAuthenticated,)

    def owned_consumer(self, model, *args, **kwargs):
        try:
            return get_object_or_404(
                model, *args, model_schematic__owner=self.request.user,
                **kwargs)
        except model.MultipleObjectsReturned:
            raise Http404


class LTIExist(OwnerView):

    def get(self, request, save_id):
        consumer = self.owned_consumer(
            lticonsumer, Q(model_schematic__save_id=save_id) |
            Q(initial_schematic__save_id=save_id))
        host = request.get_host()
        if consumer.initial_schematic_id:
            save_id = consumer.initial_schematic.save_id
        save_id = str(save_id)
        init_sch_serialized = StateSaveSerializer(
            instance=consumer.initial_schematic)
        model_sch_serialized = StateSaveSerializer(
            instance=consumer.model_schematic)
        protocol = 'https://' if request.is_secure() else 'http://'
        config_url = protocol + host + "/api/lti/auth/" + save_id + "/"
        response_data = {
            "consumer_key": consumer.consumer_key,
            "secret_key": consumer.secret_key,
            "config_url": config_url,
            "score": consumer.score,
            "initial_schematic": init_sch_serialized.data,
            "model_schematic": model_sch_serialized.data,
            "test_case": consumer.test_case.id if consumer.test_case else None,
            "scored": consumer.scored,
            "id": consumer.id,
            "sim_params": consumer.sim_params
        }
        return Response(response_data,
                        status=status.HTTP_200_OK)


class ArduinoLTIExist(OwnerView):

    def get(self, request, save_id):
        consumer = self.owned_consumer(
            ArduinLTIConsumer, Q(model_schematic__save_id=save_id) |
            Q(initial_schematic__save_id=save_id))
        host = request.get_host()
        if consumer.initial_schematic_id:
            save_id = consumer.initial_schematic.save_id
        save_id = str(save_id)
        init_sch_serialized = StateSaveSerializer(
            instance=consumer.initial_schematic)
        model_sch_serialized = StateSaveSerializer(
            instance=consumer.model_schematic)
        protocol = 'https://' if request.is_secure() else 'http://'
        config_url = protocol + host + "/api/lti/arduino/auth/" + save_id + "/"
        response_data = {
            "consumer_key": consumer.consumer_key,
            "secret_key": consumer.secret_key,
            "config_url": config_url,
            "score": consumer.score,
            "initial_schematic": init_sch_serialized.data,
            "model_schematic": model_sch_serialized.data,
            "test_case": consumer.test_case.id if consumer.test_case else None,
            "scored": consumer.scored,
            "id": consumer.id,
            "view_code": consumer.view_code,
            "con_weightage": consumer.con_weightage
            # "sim_params": consumer.sim_params
        }
        return Response(response_data,
                        status=status.HTTP_200_OK)


class ArduinoLTIViewCode(APIView):
    def get(self, request, ltiID):
        session = get_object_or_404(
            ArduinoLTISession, pk=ltiID, lti_consumer__isnull=False)
        consumer = session.lti_consumer
        return Response(data={"view": consumer.view_code},
                        status=status.HTTP_200_OK)


class LTIAllConsumers(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        saves = StateSave.objects.filter(owner=self.request.user)
        consumers = []
        for save in saves:
            if save.model_schematic.all().first():
                consumers.append(consumerExistsSerializer(
                    save.model_schematic.all().first()).data)
        return Response(consumers,
                        status=status.HTTP_200_OK)


class LTIBuildApp(OwnerView):

    @swagger_auto_schema(request_body=consumerSerializer,
                         responses={201: consumerResponseSerializer})
    def post(self, request):
        serialized = consumerSerializer(
            data=request.data, context={'request': request})
        if serialized.is_valid():
            model = serialized.validated_data['model_schematic']
            if not lticonsumer.objects.filter(
                    initial_schematic=model).exists():
                consumer = serialized.save()
                saved_state = consumer.initial_schematic
                saved_state.shared = True
                saved_state.save(update_fields=['shared'])
                host = request.get_host()
                protocol = 'https://' if request.is_secure() else 'http://'
                url = protocol + host + "/api/lti/auth/" + \
                    str(saved_state.save_id) + "/"
                response_data = {
                    "consumer_key": serialized.data.get('consumer_key'),
                    "secret_key": consumer.secret_key,
                    "config_url": url,
                    "score": serialized.data.get('score'),
                    "initial_schematic": str(serialized.data[
                        "initial_schematic"]),
                    "model_schematic": str(serialized.data["model_schematic"]),
                    "test_case": serialized.data['test_case'],
                    "scored": serialized.data['scored'],
                    "id": serialized.data['id'],
                    "sim_params": serialized.data['sim_params']
                }
                response_serializer = consumerResponseSerializer(
                    data=response_data
                )
                if response_serializer.is_valid():
                    return Response(response_serializer.data,
                                    status=status.HTTP_201_CREATED)
                else:
                    return Response(response_serializer.errors,
                                    status=status.HTTP_400_BAD_REQUEST)
            return Response(data={"error": "Model schematic cannot be initial "
                                  "schematic for other LTI apps"},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response(serialized.errors, status=status.HTTP_400_BAD_REQUEST)


class ArduinoLTIBuildApp(OwnerView):

    @swagger_auto_schema(request_body=ArduinoConsumerSerializer,
                         responses={201: ArduinoConsumerResponseSerializer})
    def post(self, request):
        serialized = ArduinoConsumerSerializer(
            data=request.data, context={'request': request})
        if serialized.is_valid():
            model = serialized.validated_data['model_schematic']
            if not ArduinLTIConsumer.objects.filter(
                    initial_schematic=model).exists():
                consumer = serialized.save()
                saved_state = consumer.initial_schematic
                saved_state.shared = True
                saved_state.save(update_fields=['shared'])
                host = request.get_host()
                protocol = 'https://' if request.is_secure() else 'http://'
                url = protocol + host + "/api/lti/arduino/auth/" + \
                    str(saved_state.save_id) + "/"
                response_data = {
                    "consumer_key": serialized.data.get('consumer_key'),
                    "secret_key": consumer.secret_key,
                    "config_url": url,
                    "score": serialized.data.get('score'),
                    "initial_schematic": str(serialized.data[
                        "initial_schematic"]),
                    "model_schematic": str(serialized.data["model_schematic"]),
                    "test_case": serialized.data['test_case'],
                    "scored": serialized.data['scored'],
                    "id": serialized.data['id'],
                    "view_code": serialized.data['view_code'],
                    "con_weightage": serialized.data['con_weightage']
                }
                response_serializer = ArduinoConsumerResponseSerializer(
                    data=response_data
                )
                if response_serializer.is_valid():
                    return Response(response_serializer.data,
                                    status=status.HTTP_201_CREATED)
                else:
                    return Response(response_serializer.errors,
                                    status=status.HTTP_400_BAD_REQUEST)
            return Response(data={"error": "Model schematic cannot be initial "
                                  "schematic for other LTI apps"},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response(serialized.errors, status=status.HTTP_400_BAD_REQUEST)


class LTIUpdateAPP(OwnerView):

    @swagger_auto_schema(request_body=consumerSerializer)
    def post(self, request):
        consumer = self.owned_consumer(lticonsumer, pk=request.data.get('id'))
        serialized = consumerSerializer(
            consumer, data=request.data, context={'request': request})
        if serialized.is_valid():
            consumer = serialized.save()
            consumer.initial_schematic.shared = True
            consumer.initial_schematic.save(update_fields=['shared'])
            host = request.get_host()
            protocol = 'https://' if request.is_secure() else 'http://'
            url = protocol + host + "/api/lti/auth/" + \
                str(consumer.initial_schematic.save_id) + "/"
            response_data = {
                "consumer_key": serialized.data.get('consumer_key'),
                "secret_key": consumer.secret_key,
                "config_url": url,
                "score": serialized.data.get('score'),
                "initial_schematic": str(serialized.data[
                    "initial_schematic"]),
                "model_schematic": str(serialized.data["model_schematic"]),
                "test_case": serialized.data['test_case'],
                "scored": serialized.data['scored'],
                "id": consumer.id,
                "sim_params": serialized.data['sim_params']
            }
            return Response(response_data, status=status.HTTP_200_OK)
        else:
            return Response(serialized.errors,
                            status=status.HTTP_400_BAD_REQUEST)


class ArduinoLTIUpdateAPP(OwnerView):

    @swagger_auto_schema(request_body=ArduinoConsumerSerializer)
    def post(self, request):
        consumer = self.owned_consumer(
            ArduinLTIConsumer, pk=request.data.get('id'))
        serialized = ArduinoConsumerSerializer(
            consumer, data=request.data, context={'request': request})
        if serialized.is_valid():
            consumer = serialized.save()
            consumer.initial_schematic.shared = True
            consumer.initial_schematic.save(update_fields=['shared'])
            host = request.get_host()
            protocol = 'https://' if request.is_secure() else 'http://'
            url = protocol + host + "/api/lti/arduino/auth/" + \
                str(consumer.initial_schematic.save_id) + "/"
            response_data = {
                "consumer_key": serialized.data.get('consumer_key'),
                "secret_key": consumer.secret_key,
                "config_url": url,
                "score": serialized.data.get('score'),
                "initial_schematic": str(serialized.data[
                    "initial_schematic"]),
                "model_schematic": str(serialized.data["model_schematic"]),
                "test_case": serialized.data['test_case'],
                "scored": serialized.data['scored'],
                "id": consumer.id,
                "view_code": serialized.data['view_code'],
                "con_weightage": serialized.data['con_weightage']
            }
            return Response(response_data, status=status.HTTP_200_OK)
        else:
            return Response(serialized.errors,
                            status=status.HTTP_400_BAD_REQUEST)


class LTIDeleteApp(OwnerView):

    def delete(self, request, id):
        consumer = self.owned_consumer(lticonsumer, model_schematic=id)
        consumer.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ArduinoLTIDeleteApp(OwnerView):

    def delete(self, request, id):
        consumer = self.owned_consumer(ArduinLTIConsumer, model_schematic=id)
        consumer.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class LTIConfigView(View):
    def get(self, request, save_id):
        try:
            saved_state = StateSave.objects.get(save_id=save_id, shared=True)
        except (StateSave.DoesNotExist, StateSave.MultipleObjectsReturned):
            return render(request, 'ltiAPI/denied.html')
        domain = self.request.get_host()
        launch_url = '%s://%s/%s' % (
            self.request.scheme, domain,
            settings.LTI_TOOL_CONFIGURATION.get('launch_url'))
        ctx = {
            'domain': domain,
            'launch_url': launch_url,
            'title': saved_state.name + ' and ' + str(saved_state.save_id),
            'description': str(saved_state.description),
            'course_navigation': settings.LTI_TOOL_CONFIGURATION.get(
                'course_navigation'
            ),
        }
        return render(request, 'ltiAPI/config.xml', context=ctx,
                      content_type='text/xml; charset=utf-8')


class LTIAuthView(APIView):
    """Verify the assignment's launch before creating a student session."""
    permission_classes = (AllowAny,)
    consumer_model = lticonsumer
    session_model = ltiSession

    def editor_path(self):
        return "/eda/#editor"

    def post(self, request, save_id):
        params = {key: request.data[key] for key in request.data}
        headers = request.META.copy()
        headers.pop('HTTP_COOKIE', None)
        headers.setdefault('HTTP_SEC_FETCH_DEST', 'iframe')
        headers.setdefault('HTTP_SEC_FETCH_MODE', 'navigate')
        headers.setdefault('HTTP_SEC_FETCH_SITE', 'cross-site')
        ltikeys = ['user_id', 'lis_result_sourcedid',
                   'lis_outcome_service_url', 'oauth_nonce',
                   'oauth_timestamp', 'oauth_consumer_key',
                   'oauth_signature_method',
                   'oauth_version', 'oauth_signature']
        ltidata = {key: params.get(key) for key in ltikeys}
        ltidata['oauth_version'] = params.get('oauth_version', '1.0')
        if not all(ltidata[key] for key in ltikeys
                   if key.startswith('oauth_')):
            return HttpResponseRedirect(get_reverse('ltiAPI:denied'))
        try:
            consumer = self.consumer_model.objects.get(
                consumer_key=ltidata['oauth_consumer_key'],
                initial_schematic__save_id=save_id)
            verified = verify_request_common(
                consumer_credentials(consumer), request.build_absolute_uri(),
                request.method, headers, params)
        except (self.consumer_model.DoesNotExist,
                self.consumer_model.MultipleObjectsReturned, LTIException):
            return HttpResponseRedirect(get_reverse('ltiAPI:denied'))
        if verified is False:
            return HttpResponseRedirect(get_reverse('ltiAPI:denied'))

        session = self.session_model.objects.create(
            lti_consumer=consumer, **ltidata)
        initial = consumer.initial_schematic
        query = urlencode({
            'id': initial.save_id, 'branch': initial.branch,
            'version': initial.version, 'lti_id': session.id,
            'lti_user_id': session.user_id or '',
            'lti_nonce': session.oauth_nonce
        })
        return HttpResponseRedirect(request.build_absolute_uri(
            self.editor_path() + '?' + query))


class ArduinoLTIAuthView(LTIAuthView):
    consumer_model = ArduinLTIConsumer
    session_model = ArduinoLTISession

    def editor_path(self):
        if settings.DEBUG:
            return "/arduino/#/simulator"
        return "/arduino/#simulator"


def submission_session(model, request):
    data = request.data.get('ltisession')
    if not isinstance(data, dict) or not data.get('oauth_nonce'):
        raise Http404
    return get_object_or_404(
        model, pk=data.get('id'), user_id=data.get('user_id'),
        oauth_nonce=data['oauth_nonce'],
        oauth_consumer_key=F('lti_consumer__consumer_key'))


def submission_schematic(request):
    # A student submits a new copy, never the assignment itself.
    owner = request.user if request.user.is_authenticated else None
    try:
        return get_object_or_404(
            StateSave, save_id=request.data.get('schematic'), owner=owner,
            model_schematic__isnull=True, initial_schematic__isnull=True,
            arduino_model_schematic__isnull=True,
            arduino_initial_schematic__isnull=True)
    except StateSave.MultipleObjectsReturned:
        raise Http404


class LTIPostGrade(APIView):
    permission_classes = [AllowAny, ]

    @swagger_auto_schema(request_body=SubmissionSerializer)
    def post(self, request):
        """
        Post grade to LTI consumer using XML
        :param: score: 0 <= score <= 1. (Score MUST be between 0 and 1)
        :return: True if post successful and score valid
        :exception: LTIPostMessageException if call failed
        """
        lti_session = submission_session(ltiSession, request)
        consumer = lti_session.lti_consumer
        sim_id = request.data.get('student_simulation')
        simulations = lti_session.simulations
        sim = (get_object_or_404(simulations, pk=sim_id)
               if sim_id is not None else None)
        schematic = submission_schematic(request)
        if sim and sim.result is None:
            return Response(
                data={"message": "Your simulation has not finished yet. "
                                 "Submit again when it has."},
                status=status.HTTP_409_CONFLICT)
        if sim and consumer.test_case and \
                'data' not in (consumer.test_case.result or {}):
            return Response(
                data={"message": "This assignment has no usable reference "
                                 "result. Tell your teacher."},
                status=status.HTTP_409_CONFLICT)
        schematic.shared = True
        schematic.is_submission = True
        schematic.save(update_fields=['shared', 'is_submission'])
        if(sim and consumer.test_case):
            score, comparison_result, rubric_breakdown = process_submission(
                consumer.test_case.result, sim.result, consumer.sim_params,
                consumer.rubric_weights)
        else:
            score = consumer.score
            comparison_result = None
            rubric_breakdown = None
        submission_data = {
            "project": consumer,
            "student": schematic.owner,
            "score": score,
            "ltisession": lti_session,
            "schematic": schematic,
            "student_simulation": sim,
            "comparison_result": comparison_result,
            "rubric_breakdown": rubric_breakdown
        }
        submission = Submission.objects.create(**submission_data)
        submission.passback_status = 'pending'
        submission.save()
        send_grade_passback.delay(submission.id)
        msg = 'Your score was submitted. Grade sync with your ' \
              'classroom is in progress.'
        if consumer.scored:
            response_data = {
                "message": msg,
                "score": score,
                "given": sim.result if sim else None,
                "comparison_result": comparison_result,
                "sim_params": consumer.sim_params,
                "rubric_breakdown": rubric_breakdown,
            }
        else:
            response_data = {
                "message": msg,
                "score": score,
                "expected": consumer.test_case.result,
                "given": sim.result if sim else None,
                "comparison_result": comparison_result,
                "sim_params": consumer.sim_params,
                "rubric_breakdown": rubric_breakdown,
            }
        return Response(data=response_data, status=status.HTTP_200_OK)


class ArduinoLTIPostGrade(APIView):
    permission_classes = [AllowAny, ]

    @swagger_auto_schema(request_body=SubmissionSerializer)
    def post(self, request):
        """
        Post grade to LTI consumer using XML
        :param: score: 0 <= score <= 1. (Score MUST be between 0 and 1)
        :return: True if post successful and score valid
        :exception: LTIPostMessageException if call failed
        """
        lti_session = submission_session(ArduinoLTISession, request)
        consumer = lti_session.lti_consumer
        sim_id = request.data.get('student_simulation')
        simulations = ArduinoLTISimData.objects.filter(session_id=lti_session)
        sim = (get_object_or_404(simulations, pk=sim_id)
               if sim_id is not None else None)
        schematic = submission_schematic(request)
        schematic.shared = True
        schematic.is_submission = True
        schematic.save(update_fields=['shared', 'is_submission'])
        if(sim and consumer.test_case):
            score, evaluated = arduino_eval(consumer.test_case.result,
                                            sim.result, consumer.con_weightage,
                                            consumer.score)
            if evaluated is False:
                return Response(
                    data={"error": "Insufficient data points for evaluation"},
                    status=500)
        else:
            score = 0
        submission_data = {
            "project": consumer,
            "student": schematic.owner,
            "score": score,
            "ltisession": lti_session,
            "schematic": schematic,
            "student_simulation": sim
        }
        submission = ArduinoSubmission.objects.create(**submission_data)
        submission.passback_status = 'pending'
        submission.save()
        send_arduino_grade_passback.delay(submission.id)
        msg = 'Your score : ' + str(score) + ' was submitted. ' \
              'Grade sync with your classroom is in progress.'
        if consumer.scored:
            response_data = {
                "message": msg,
                "score": score,
                "given": sim.result if sim else None
            }
        else:
            response_data = {
                "message": msg,
                "score": score,
                "expected": consumer.test_case.result,
                "given": sim.result if sim else None
            }
        return Response(data=response_data, status=status.HTTP_200_OK)


class GetLTISubmission(OwnerView):

    def get(self, request, save_id, version, branch):
        consumer = self.owned_consumer(
            lticonsumer, model_schematic__save_id=save_id,
            model_schematic__branch=branch,
            model_schematic__version=version)
        # print(consumer)
        submissions = consumer.submission_set.all()
        # print(submissions)
        serialized = GetSubmissionsSerializer(submissions, many=True)
        return Response(serialized.data, status=status.HTTP_200_OK)


class GetArduinoLTISubmission(OwnerView):

    def get(self, request, save_id, version, branch):
        consumer = self.owned_consumer(
            ArduinLTIConsumer, model_schematic__save_id=save_id,
            model_schematic__branch=branch,
            model_schematic__version=version)
        # print(consumer)
        submissions = consumer.arduinosubmission_set.all()
        # print(submissions)
        serialized = GetArduinoSubmissionsSerializer(submissions, many=True)
        return Response(serialized.data, status=status.HTTP_200_OK)


class ResendGradePassback(OwnerView):
    """
    Manually retrigger grade passback for a submission stuck at
    'failed' status.
    """
    def post(self, request, submission_id):
        submission = get_object_or_404(
            Submission, id=submission_id,
            project__model_schematic__owner=request.user)
        submission.passback_status = 'pending'
        submission.save()
        send_grade_passback.delay(submission.id)
        return Response(
            data={"message": "Grade resend has been queued"},
            status=status.HTTP_200_OK)


class ArduinoResendGradePassback(OwnerView):
    """
    Arduino variant of ResendGradePassback.
    """
    def post(self, request, submission_id):
        submission = get_object_or_404(
            ArduinoSubmission, id=submission_id,
            project__model_schematic__owner=request.user)
        submission.passback_status = 'pending'
        submission.save()
        send_arduino_grade_passback.delay(submission.id)
        return Response(
            data={"message": "Grade resend has been queued"},
            status=status.HTTP_200_OK)


class LTISubmissionAnalytics(OwnerView):
    """
    Aggregated analytics for all submissions to a given LTI consumer:
    score distribution, average/median score, and the most common
    per-parameter failure points across the class.
    """
    def get(self, request, consumer_id):
        import statistics
        from collections import Counter

        consumer = self.owned_consumer(lticonsumer, id=consumer_id)

        submissions = consumer.submission_set.all()
        scores = [s.score for s in submissions if s.score is not None]

        if scores:
            avg_score = round(sum(scores) / len(scores), 3)
            median_score = round(statistics.median(scores), 3)
        else:
            avg_score = None
            median_score = None

        bucket_edges = [0, 0.2, 0.4, 0.6, 0.8, 1.01]
        bucket_labels = ["0-20%", "20-40%", "40-60%",
                          "60-80%", "80-100%"]
        distribution = [0] * len(bucket_labels)
        for sc in scores:
            for i in range(len(bucket_edges) - 1):
                if bucket_edges[i] <= sc < bucket_edges[i + 1]:
                    distribution[i] += 1
                    break

        failure_counter = Counter()
        for s in submissions:
            cr = s.comparison_result
            if not cr or cr == "Same Values":
                continue
            for param in cr.get("different", []):
                failure_counter[param] += 1
            for param in cr.get("missing", []):
                failure_counter[param] += 1

        common_failures = [
            {"parameter": param, "count": count}
            for param, count in failure_counter.most_common(10)
        ]

        date_counter = Counter()
        for s in submissions:
            if s.submitted_at:
                date_counter[s.submitted_at.date().isoformat()] += 1
        submissions_over_time = [
            {"date": d, "count": c}
            for d, c in sorted(date_counter.items())
        ]

        return Response(data={
            "total_submissions": submissions.count(),
            "average_score": avg_score,
            "median_score": median_score,
            "score_distribution": [
                {"range": bucket_labels[i], "count": distribution[i]}
                for i in range(len(bucket_labels))
            ],
            "common_failures": common_failures,
            "submissions_over_time": submissions_over_time,
        }, status=status.HTTP_200_OK)


class ArduinoLTISimulationDataView(APIView):
    """
    Arduino LTI Simulation Data
    """

    permission_classes = (AllowAny,)
    methods = ['GET', 'POST']

    def session_for_circuit(self, save_id, lti_id):
        # The simulator opens the initial circuit or a submitted copy.
        return get_object_or_404(
            ArduinoLTISession.objects.distinct(),
            Q(lti_consumer__initial_schematic_id=save_id) |
            Q(arduinosubmission__schematic_id=save_id),
            pk=lti_id, lti_consumer__isnull=False)

    @swagger_auto_schema(request_body=ArduinoLTISimulationDataSerializer)
    def post(self, request, save_id, lti_id):
        session = self.session_for_circuit(save_id, lti_id)
        if not request.data:
            return Response({"error": "Simulation data not passed"},
                            status=status.HTTP_400_BAD_REQUEST)
        ArduinoLTISimData.objects.create(
            session_id=session, circuit_id_id=save_id,
            result=str(request.data))
        return Response({"success": "Record Successfully Saved"},
                        status=status.HTTP_200_OK)

    def get(self, request, save_id, lti_id):
        session = self.session_for_circuit(save_id, lti_id)
        queryset = ArduinoLTISimData.objects.filter(
            session_id=session, circuit_id=save_id)
        serial = ArduinoLTISimulationDataSerializer(queryset, many=True)
        return Response(serial.data, status=status.HTTP_200_OK)
