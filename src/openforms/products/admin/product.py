from uuid import UUID

from django import forms
from django.contrib import admin
from django.db.models import Q
from django.urls import path, reverse
from django.urls.resolvers import URLPattern
from django.utils.translation import gettext_lazy as _

import requests
from maykin_api_clients.contrib.open_product.product_types import ProductType
from maykin_api_clients.core.exceptions import ClientError, ClientResourceNotFoundError

from openforms.media_assets import get_custom_assets

from ..client import get_open_product_client
from ..constants import ProductSourceChoices
from ..models import Product, ProductConfiguration
from .views import ProducctypeChoicesView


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


class ProductTypeWidget(forms.Select):
    """
    Custom widget for rendering product type interaction buttons.

    This is used for rendering a button which allows the users to select a product type
    from a fetched list. This list is coming from the Open product API.
    """

    template_name = "admin/products/product_widget.html"

    def get_context(
        self, name: str, value: object, attrs: dict[str, object] | None
    ) -> dict[str, object]:
        context = super().get_context(name, value, attrs)

        product_config = ProductConfiguration.get_solo()
        context["widget"].update(
            {
                "external_product_disabled": not bool(
                    product_config.open_product_service
                ),
                "api_url": reverse("admin:products_producttype_choices"),
            }
        )
        return context

    @property
    def media(self):
        return get_custom_assets()


class ProductAdminForm(forms.ModelForm):
    producttype_select = forms.CharField(
        required=False,
        widget=ProductTypeWidget(),
    )

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)

        # TODO
        # remove this when the price is implemented
        self.fields["price"].required = False

        # the uuid and producttype uuid should always be populated on the frontend and
        # validated in the backend too (they are already handled by django as readonly
        # so the user cannot provide a value)
        self.fields["uuid"].widget.attrs["readonly"] = True
        self.fields["producttype_uuid"].widget.attrs["readonly"] = True

    def _clean_local_product(self, cleaned_data: dict[str, object]) -> None:
        producttype_select = cleaned_data.get("producttype_select")
        product_type_uuid = cleaned_data.get("producttype_uuid")
        price = cleaned_data.get("price")

        if not price:
            self.add_error("price", _("This field is required."))

        if producttype_select or product_type_uuid:
            self.add_error(
                "price", _("Product type ID cannot be defined for local products.")
            )

    def _clean_external_product(self, cleaned_data: dict[str, object]) -> None:
        uuid = cleaned_data.get("uuid")
        producttype_uuid = cleaned_data.get("producttype_uuid")
        name = cleaned_data.get("name")

        if not producttype_uuid:
            self.add_error("producttype_uuid", _("This field is required."))
            return

        if producttype_uuid != uuid:
            self.add_error(
                None, _("The 'UUID' and the 'Producttype ID' must be identical")
            )
            return

        assert isinstance(producttype_uuid, UUID)

        producttype = self._retrieve_external_producctype(producttype_uuid)
        if producttype and name != producttype.naam:
            self.add_error(None, _("Invalid data"))

    def _retrieve_external_producctype(
        self, producttype_uuid: UUID
    ) -> ProductType | None:
        with get_open_product_client() as client:
            try:
                return client.ProductType.retrieve(uuid=producttype_uuid)

            # TODO
            # for now,we only have the basic exceptions - update according to
            # the proper exceptions raised by maykin-api-clients when these are
            # implemented
            except ClientResourceNotFoundError:
                self.add_error("producttype_uuid", _("Invalid product type ID."))
            except (requests.exceptions.HTTPError, ClientError):
                self.add_error(
                    "producttype_uuid",
                    _(
                        "There was an unknown problem retrieving the "
                        "producttype from Open Product. Please check the "
                        "service configuration."
                    ),
                )

        return None

    def clean(self) -> dict[str, object]:
        cleaned_data = super().clean() or {}

        product_source = cleaned_data.get("product_source")
        is_local = product_source == ProductSourceChoices.local
        if is_local:
            self._clean_local_product(cleaned_data)
        else:
            self._clean_external_product(cleaned_data)

        return cleaned_data

    class Meta:
        fields = (
            "producttype_select",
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

    @admin.display(description=_("external product"), boolean=True)
    def is_external_product(self, instance: Product) -> bool:
        return instance.product_source != ProductSourceChoices.local

    def get_urls(self) -> list[URLPattern]:
        existing_urls = super().get_urls()

        custom_urls = [
            path(
                "producttype/",
                self.admin_site.admin_view(ProducctypeChoicesView.as_view()),
                name="products_producttype_choices",
            ),
        ]
        return custom_urls + existing_urls
