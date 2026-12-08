from collections import defaultdict

from django import forms
from django.contrib import admin
from django.db.models import Q
from django.http import HttpRequest
from django.utils.translation import gettext_lazy as _

import requests
from maykin_api_clients.core.exceptions import (
    ClientError,
    ClientResourceNotFoundError,
)

from openforms.typing import StrOrPromise

from ..client import get_open_product_client
from ..constants import ProductSourceChoices
from ..models import Product


class OpenProductListFilter(admin.SimpleListFilter):
    title = _("External product")
    parameter_name = "is_external_product"

    def lookups(self, request, model_admin):
        return [
            ("true", _("True")),
            ("false", _("False")),
        ]

    def queryset(self, request, queryset):
        if self.value() == "true":
            return queryset.filter(~Q(product_source=ProductSourceChoices.local))
        elif self.value() == "false":
            return queryset.filter(product_source=ProductSourceChoices.local)


class ProductAdminForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if not self.instance.pk:
            self.fields["uuid"].required = False  # see default on model
            self.fields["name"].required = False  # required for local products
            self.fields["price"].required = False  # required for local products

    def clean(self):
        cleaned_data = super().clean() or {}

        errors: dict[str, list[StrOrPromise]] = defaultdict(list)
        is_update = bool(self.instance.pk)
        product_source = cleaned_data.get("product_source")
        product_type_uuid = cleaned_data.get("producttype_uuid")
        name = cleaned_data.get("name")

        # no need to check during update because all the following fields are read only
        if not is_update:
            is_local = product_source == ProductSourceChoices.local

            if is_local and product_type_uuid:
                errors["producttype_uuid"].append(
                    _("Product type ID cannot be defined for local products.")
                )
            if not is_local and not product_type_uuid:
                errors["producttype_uuid"].append(
                    _("Product type ID is required for external products.")
                )
            if not is_local and name:
                errors["name"].append(
                    _("Name cannot be filled in for external products.")
                )
            if is_local and not name:
                errors["name"].append(_("Name is required for local products."))

            # try to restrict the API calls to only when it's really needed
            if not errors and not is_local and product_type_uuid:
                with get_open_product_client() as client:
                    try:
                        retrieved_product_type = client.ProductType.retrieve(
                            uuid=product_type_uuid
                        )
                        # populate the name field with the retrieved product type's name
                        cleaned_data["name"] = retrieved_product_type.naam

                    # TODO
                    # for now,we only have the basic exceptions - update according to
                    # the proper exceptions raised by maykin-api-clients when these are
                    # implemented
                    except ClientResourceNotFoundError:
                        errors["producttype_uuid"].append(_("Invalid product type ID."))
                    except (requests.exceptions.HTTPError, ClientError):
                        errors["producttype_uuid"].append(
                            _(
                                "There was an unknown problem retrieving the "
                                "producttype from Open Product. Please check the "
                                "service configuration."
                            )
                        )

        if errors:
            raise forms.ValidationError(errors)

        return cleaned_data

    class Meta:
        fields = (
            "uuid",
            "product_source",
            "producttype_uuid",
            "price",
            "name",
            "information",
        )


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "product_source", "is_external_product")
    list_filter = (OpenProductListFilter,)

    form = ProductAdminForm

    def get_readonly_fields(
        self, request: HttpRequest, obj: Product | None = None
    ) -> list[str]:
        if (
            obj
            and obj.product_source != ProductSourceChoices.local
            and obj.producttype_uuid
        ):
            return ["uuid", "product_source", "producttype_uuid", "price", "name"]
        # this prevents users from trying to modify a local to an external product which
        # causes a lot of problems now. This will be fixed with the proper UI changes.
        elif obj and obj.product_source == ProductSourceChoices.local:
            return ["product_source", "producttype_uuid"]

        return []

    @admin.display(description=_("external product"), boolean=True)
    def is_external_product(self, instance: Product) -> bool:
        return instance.product_source != ProductSourceChoices.local
