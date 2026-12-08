from django import forms
from django.contrib import admin
from django.core.cache import cache
from django.utils.translation import gettext as _

import msgspec
from maykin_api_clients.contrib.open_product import ContentLabel
from maykin_api_clients.contrib.open_product.common import PaginatedResponseBody
from solo.admin import SingletonModelAdmin

from ..client import get_open_product_client
from ..constants import CONTENT_LABELS_LOOKUP_CACHE_TIMEOUT
from ..models import ProductConfiguration


class ProductConfigurationForm(forms.ModelForm):
    class Meta:
        model = ProductConfiguration
        fields = (
            "open_product_service",
            "content_labels",
        )

    def clean(self):
        cleaned_data = super().clean() or {}

        form_labels = cleaned_data.get("content_labels")
        form_service = cleaned_data.get("open_product_service")

        if not form_labels or not form_service:
            return cleaned_data

        with get_open_product_client(form_service) as client:
            # django types do not help us here (ANY | None)
            cached_result = cache.get_or_set(
                key=f"content_labels|get_content_labels|{form_service.slug}",
                default=lambda: msgspec.to_builtins(client.ContentLabel.list()),
                timeout=CONTENT_LABELS_LOOKUP_CACHE_TIMEOUT,
            )
            assert cached_result is not None
            results = msgspec.convert(
                cached_result, type=PaginatedResponseBody[ContentLabel]
            ).results
            fetched_labels = {item.naam for item in results}
            unknown_labels = [
                label for label in form_labels if label not in fetched_labels
            ]

            if unknown_labels:
                self.add_error(
                    "content_labels",
                    _("Unknown labels were provided: {labels}.").format(
                        labels=", ".join(sorted(unknown_labels))
                    ),
                )

        return cleaned_data


@admin.register(ProductConfiguration)
class ProductConfigurationAdmin(SingletonModelAdmin):
    form = ProductConfigurationForm
