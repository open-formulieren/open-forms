from collections.abc import Collection
from typing import TypedDict
from uuid import UUID

from django.utils.translation import gettext as _

import msgspec
import requests
from drf_spectacular.utils import extend_schema
from maykin_api_clients.contrib.open_product.common import PaginatedResponseBody
from maykin_api_clients.contrib.open_product.product_types import (
    ProductType,
    ProductTypeParams,
)
from maykin_api_clients.core.exceptions import (
    ClientError,
)
from rest_framework import authentication, permissions, status
from rest_framework.exceptions import APIException
from rest_framework.views import APIView

from openforms.api.serializers import ExceptionSerializer
from openforms.api.views import ListMixin

from ..client import get_open_product_client
from .serializers import ProductTypeResultSerializer


class ProductTypeResultsReturn(TypedDict):
    value: UUID
    label: str


class ExternalServiceException(APIException):
    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = _(
        "There was an unknown problem retrieving the product type from the external "
        "source. Please check the service configuration."
    )
    default_code = "external_service_error"


extend_schema(
    summary=_("Get a list of external product types"),
    responses={
        200: ProductTypeResultSerializer(many=True),
        403: ExceptionSerializer,
        404: ExceptionSerializer,
        502: ExternalServiceException,
    },
)


class ProductTypeResultsView(ListMixin[ProductType], APIView):
    """
    List all external product types a user can choose when creating a product.

    This is is used for external products shown in the admin page of the product model.
    A service is necessary to be configured in order to talk to the external source/API.
    """

    authentication_classes = (authentication.SessionAuthentication,)
    permission_classes = (permissions.IsAdminUser,)
    serializer_class = ProductTypeResultSerializer

    def get_objects(self) -> Collection[ProductTypeResultsReturn]:
        params = None
        if query_params := self.request.GET:
            params = msgspec.convert(
                query_params.dict(),
                type=ProductTypeParams,
                strict=False,
            )
        with get_open_product_client() as client:
            producttypes: PaginatedResponseBody[ProductType] | None
            try:
                producttypes = client.ProductType.list(params=params)
            # TODO
            # for now,we only have the basic exceptions - update according to
            # the proper exceptions raised by maykin-api-clients when these are
            # implemented
            except (requests.exceptions.HTTPError, ClientError) as exc:
                producttypes = None
                raise ExternalServiceException() from exc
            else:
                return [
                    {"value": product_type.uuid, "label": product_type.naam}
                    for product_type in producttypes.results
                ]
