from typing import TypedDict, Unpack
from uuid import UUID

from django.db import OperationalError, transaction
from django.http import Http404
from django.utils.translation import gettext_lazy as _

from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from openforms.api.exceptions import Conflict
from openforms.api.serializers import ExceptionSerializer

from ...api.parsers import FormCamelCaseJSONParser
from ...api.permissions import FormAPIPermissions
from ...api.renderers import FormCamelCaseJSONRenderer
from ...models.form import Form
from .serializers import FormSerializer


class KwargsType(TypedDict):
    uuid: UUID


# Uses "PUT as create", see https://www.django-rest-framework.org/api-guide/generic-views/#put-as-create
# and diff from rest framework version 3.0 and earlier (b106ebd2c0a19107f12d5b87cfbe0083aaaa60b9)
@extend_schema_view(
    update=extend_schema(
        summary=_("Create or update all details of a form"),
        tags=["forms"],
    ),
)
class FormViewSet(viewsets.GenericViewSet[Form]):
    parser_classes = (FormCamelCaseJSONParser,)
    renderer_classes = (FormCamelCaseJSONRenderer,)
    queryset = Form.objects.all()
    lookup_field = "uuid"
    lookup_url_kwarg = "uuid"
    serializer_class = FormSerializer
    permission_classes = (FormAPIPermissions,)

    @transaction.atomic()
    def update(self, request: Request, **kwargs: Unpack[KwargsType]) -> Response:
        try:
            self.object = self.get_object()
        except Http404:
            self.object = None

        lookup_url_kwarg = self.lookup_url_kwarg or "uuid"
        serializer = self.get_serializer(
            self.object,
            data=request.data,
            context={
                **self.get_serializer_context(),
                "form_uuid": kwargs[lookup_url_kwarg],
            },
        )

        serializer.is_valid(raise_exception=True)

        try:
            serializer.save()
        except OperationalError as exc:
            raise Conflict() from exc

        if self.object is None:
            status_code = status.HTTP_201_CREATED
        else:
            status_code = status.HTTP_200_OK
        return Response(serializer.data, status=status_code)

    @extend_schema(
        summary=_("Reset the submission counter"),
        tags=["forms"],
        request=None,
        responses={
            status.HTTP_204_NO_CONTENT: None,
            status.HTTP_401_UNAUTHORIZED: ExceptionSerializer,
            status.HTTP_403_FORBIDDEN: ExceptionSerializer,
            status.HTTP_404_NOT_FOUND: ExceptionSerializer,
            status.HTTP_405_METHOD_NOT_ALLOWED: ExceptionSerializer,
        },
    )
    @action(
        methods=("post",),
        detail=True,
        url_path="submission-counter-reset",
    )
    @transaction.atomic()
    def submission_counter_reset(self, request: Request, *args, **kwargs):
        form = self.get_object()
        form.submission_counter = 0
        form.save(update_fields=("submission_counter",))
        return Response(status=status.HTTP_204_NO_CONTENT)
