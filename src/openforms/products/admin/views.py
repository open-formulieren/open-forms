from django.contrib.auth.mixins import PermissionRequiredMixin
from django.http import JsonResponse
from django.utils.translation import gettext as _
from django.views import View

import msgspec
import requests
from maykin_api_clients.contrib.open_product.common import PaginatedResponseBody
from maykin_api_clients.contrib.open_product.product_types import (
    ProductType,
    ProductTypeParams,
)
from maykin_api_clients.core.exceptions import (
    ClientError,
)

from ..client import get_open_product_client


class ProducctypeChoicesView(PermissionRequiredMixin, View):
    permission_required = ["products.add_product", "products.change_product"]

    def get(self, request) -> JsonResponse:
        errors: list[str] = []
        params = None
        if query_params := request.GET:
            # TODO
            # Consider doing that without msgspec, couldn't avoid the private method access.
            # Now `keywords` is not taken into account because a combination with the
            # `naam_icontains` is not yet supported by Open Product
            allowed_keys = ProductTypeParams.__struct_fields__

            params = msgspec.convert(
                {
                    key: query_params.get(key)
                    for key in allowed_keys
                    if key in query_params
                },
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
            except (requests.exceptions.HTTPError, ClientError):
                producttypes = None
                errors.append(
                    _(
                        "There was an unknown problem retrieving the "
                        "producttype from Open Product. Please check the "
                        "service configuration."
                    )
                )

        return JsonResponse(
            {
                "results": [
                    {
                        "value": str(pt.uuid),
                        "label": pt.naam,
                    }
                    for pt in (producttypes.results if producttypes else [])
                ],
                "errors": errors,
            }
        )
