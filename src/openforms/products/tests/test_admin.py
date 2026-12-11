import json
from decimal import Decimal
from unittest.mock import patch
from uuid import UUID

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils.translation import gettext as _

from django_webtest import WebTest
from furl import furl
from maykin_2fa.test import disable_admin_mfa
from maykin_api_clients.contrib.open_product import ContentLabel
from maykin_api_clients.contrib.open_product.common import PaginatedResponseBody
from zgw_consumers.models import Service

from openforms.accounts.tests.factories import (
    StaffUserFactory,
    SuperUserFactory,
    UserFactory,
)
from openforms.utils.tests.vcr import OFVCRMixin

from ..constants import ProductSourceChoices
from ..models import ProductConfiguration
from ..models.product import Product
from .factories import OpenProductServiceFactory, ProductFactory


@disable_admin_mfa()
@override_settings(LANGUAGE_CODE="en")
class ProductConfigurationAdminTests(OFVCRMixin, WebTest):
    def setUp(self):
        super().setUp()

        # we use cache for retrieving the results from the API so we have to clear that
        # for each test to get a fresh cache key (see clean method in the admin)
        self.addCleanup(cache.clear)
        self.addCleanup(ProductConfiguration.clear_cache)

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.user = SuperUserFactory.create()
        cls.opt_service = OpenProductServiceFactory.create(for_test_docker_compose=True)

        cls.url = reverse("admin:products_productconfiguration_change")

    def test_no_data_provided(self):
        response = self.app.get(self.url, user=self.user)

        form = response.forms["productconfiguration_form"]
        form["open_product_service"] = ""
        form["content_labels"] = json.dumps([])

        form_submit_response = form.submit()

        self.assertEqual(form_submit_response.status_code, 200)
        self.assertContains(
            form_submit_response,  # pyright: ignore[reportArgumentType]
            _("This field is required."),
            html=True,
        )

    def test_existing_labels_provided(self):
        response = self.app.get(self.url, user=self.user)
        form = response.forms["productconfiguration_form"]
        form["open_product_service"] = str(self.opt_service.pk)
        form["content_labels"] = json.dumps(["Voorwaarden"])

        form_submit_response = form.submit().follow()

        self.assertEqual(form_submit_response.status_code, 200)
        self.assertIn(
            _(
                "The product api configuration “ProductConfiguration object (1)” was changed successfully."
            ),
            form_submit_response.text,
        )

    def test_wrong_labels_provided(self):
        response = self.app.get(self.url, user=self.user)

        form = response.forms["productconfiguration_form"]
        form["open_product_service"] = str(self.opt_service.pk)
        form["content_labels"] = json.dumps(["Voorwaarden", "another"])

        form_submit_response = form.submit()

        self.assertEqual(form_submit_response.status_code, 200)
        self.assertContains(
            form_submit_response,  # pyright: ignore[reportArgumentType]
            _("Unknown labels were provided: another."),
            html=True,
        )

    @patch(
        "maykin_api_clients.contrib.open_product.product_types.content_labels.ContentLabelResource.list"
    )
    def test_cache_is_used_instead_of_a_new_request(self, mocked_list_labels):
        mocked_list_labels.return_value = PaginatedResponseBody(
            count=2,
            next=None,
            previous=None,
            results=[ContentLabel(naam="Test1"), ContentLabel(naam="Test2")],
        )

        response = self.app.get(self.url, user=self.user)

        form = response.forms["productconfiguration_form"]
        form["open_product_service"] = str(self.opt_service.pk)
        form["content_labels"] = json.dumps(["Voorwaarden"])

        form.submit()

        form["content_labels"] = json.dumps(["another"])
        form.submit()

        mocked_list_labels.assert_called_once()


@disable_admin_mfa()
@override_settings(LANGUAGE_CODE="en")
class ProductValidationAdminTests(OFVCRMixin, WebTest):
    valid_producctype_uuid = UUID("9903945d-b639-49da-85ed-7305817f47ad")

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.user = UserFactory.create(is_superuser=True, is_staff=True)
        cls.opt_service = OpenProductServiceFactory.create(for_test_docker_compose=True)
        cls.config = ProductConfiguration.get_solo()
        cls.config.open_product_service = cls.opt_service
        cls.config.save()

    def setUp(self):
        super().setUp()

        self.addCleanup(ProductConfiguration.clear_cache)

    # external products
    def test_create_external_product(self):
        response = self.app.get(
            reverse("admin:products_product_add"),
            user=self.user,
        )

        product_uuid = self.valid_producctype_uuid
        form = response.forms["product_form"]
        form["producttype_select"] = str(product_uuid)
        form["uuid"] = product_uuid
        form["product_source"] = ProductSourceChoices.open_product
        form["name"] = "Parkeervergunning"
        form["price"] = ""
        form["producttype_uuid"] = product_uuid
        form_response = form.submit()

        self.assertRedirects(
            form_response,  # pyright: ignore[reportArgumentType]
            reverse("admin:products_product_changelist"),
            fetch_redirect_response=False,
        )

        product = Product.objects.last()

        assert product is not None

        self.assertEqual(product.uuid, product_uuid)
        self.assertEqual(product.producttype_uuid, product_uuid)
        self.assertEqual(product.name, "Parkeervergunning")
        self.assertIsNone(product.price, None)  # TODO: retrieve this from Open Product

    def test_update_external_product(self):
        # create the product
        create_response = self.app.get(
            reverse("admin:products_product_add"),
            user=self.user,
        )

        product_uuid = self.valid_producctype_uuid
        create_form = create_response.forms["product_form"]
        create_form["producttype_select"] = str(product_uuid)
        create_form["uuid"] = product_uuid
        create_form["product_source"] = ProductSourceChoices.open_product
        create_form["name"] = "Parkeervergunning"
        create_form["price"] = ""
        create_form["producttype_uuid"] = product_uuid
        create_form.submit()

        existing_external_product = Product.objects.last()

        assert existing_external_product is not None

        self.assertEqual(existing_external_product.uuid, product_uuid)

        # change external product
        response = self.app.get(
            reverse(
                "admin:products_product_change",
                kwargs={"object_id": existing_external_product.pk},
            ),
            user=self.user,
        )

        form = response.forms["product_form"]
        form["producttype_select"] = "5d42a943-065a-46e7-8f17-54a5edbc88eb"
        form["uuid"] = UUID("5d42a943-065a-46e7-8f17-54a5edbc88eb")
        form["product_source"] = ProductSourceChoices.open_product
        form["name"] = "Identiteitskaart"
        form["price"] = ""
        form["producttype_uuid"] = UUID("5d42a943-065a-46e7-8f17-54a5edbc88eb")
        form_response = form.submit()

        self.assertRedirects(
            form_response,  # pyright: ignore[reportArgumentType]
            reverse("admin:products_product_changelist"),
            fetch_redirect_response=False,
        )

        new_product = Product.objects.get(uuid="5d42a943-065a-46e7-8f17-54a5edbc88eb")

        self.assertEqual(new_product.uuid, UUID("5d42a943-065a-46e7-8f17-54a5edbc88eb"))
        self.assertEqual(
            new_product.producttype_uuid, UUID("5d42a943-065a-46e7-8f17-54a5edbc88eb")
        )
        self.assertEqual(new_product.name, "Identiteitskaart")
        self.assertEqual(new_product.price, None)

    def test_create_external_product_with_invalid_producttype(self):
        response = self.app.get(
            reverse("admin:products_product_add"),
            user=self.user,
        )

        product_uuid = UUID("204db6ec-277b-46d9-95e4-d2f8bf35d7b5")
        form = response.forms["product_form"]
        form["producttype_select"] = str(product_uuid)
        form["uuid"] = product_uuid
        form["product_source"] = ProductSourceChoices.open_product
        form["name"] = "A name"
        form["price"] = ""
        form["producttype_uuid"] = str(product_uuid)
        form_response = form.submit()

        self.assertEqual(200, form_response.status_code)
        self.assertContains(
            form_response,  # pyright: ignore[reportArgumentType]
            _("Invalid product type ID."),
            html=True,
        )

    def test_create_external_product_with_tampered_data(self):
        response = self.app.get(
            reverse("admin:products_product_add"),
            user=self.user,
        )

        product_uuid = self.valid_producctype_uuid
        form = response.forms["product_form"]
        form["producttype_select"] = str(product_uuid)
        form["uuid"] = product_uuid
        form["product_source"] = ProductSourceChoices.open_product
        form["name"] = "Invalid name"
        form["price"] = ""
        form["producttype_uuid"] = product_uuid
        form_response = form.submit()

        self.assertEqual(200, form_response.status_code)
        self.assertContains(
            form_response,  # pyright: ignore[reportArgumentType]
            _("Invalid data"),
            html=True,
        )

    def test_different_uuid_and_producctype_uuid(self):
        response = self.app.get(
            reverse("admin:products_product_add"),
            user=self.user,
        )

        invalid_product_uuid = UUID("204db6ec-277b-46d9-95e4-d2f8bf35d7b5")
        form = response.forms["product_form"]
        form["producttype_select"] = str(self.valid_producctype_uuid)
        form["uuid"] = self.valid_producctype_uuid
        form["product_source"] = ProductSourceChoices.open_product
        form["name"] = "A name"
        form["price"] = ""
        form["producttype_uuid"] = invalid_product_uuid
        form_response = form.submit()

        self.assertEqual(200, form_response.status_code)
        self.assertContains(
            form_response,  # pyright: ignore[reportArgumentType]
            _("The 'UUID' and the 'Producttype ID' must be identical"),
            html=True,
        )

    def test_exception_is_raised_for_producttype(self):
        service = Service.objects.get()
        service.header_value = "wrong"
        service.save()

        self.config.open_product_service = service  # pyright: ignore[reportAttributeAccessIssue]
        self.config.save()

        response = self.app.get(
            reverse("admin:products_product_add"),
            user=self.user,
        )

        product_uuid = self.valid_producctype_uuid
        form = response.forms["product_form"]
        form["producttype_select"] = str(product_uuid)
        form["uuid"] = product_uuid
        form["product_source"] = ProductSourceChoices.open_product
        form["name"] = "A name"
        form["price"] = ""
        form["producttype_uuid"] = str(product_uuid)

        form_response = form.submit()

        self.assertEqual(200, form_response.status_code)
        self.assertContains(
            form_response,  # pyright: ignore[reportArgumentType]
            _(
                "There was an unknown problem retrieving the producttype from Open "
                "Product. Please check the service configuration."
            ),
            html=True,
        )

    def test_create_external_product_without_producttype_uuid(self):
        response = self.app.get(
            reverse("admin:products_product_add"),
            user=self.user,
        )

        form = response.forms["product_form"]
        form["producttype_select"] = ""
        form["uuid"] = ""
        form["product_source"] = ProductSourceChoices.open_product
        form["name"] = "Parkeervergunning"
        form["price"] = ""
        form["producttype_uuid"] = ""
        form_response = form.submit()

        form_errors = form_response.context["adminform"].errors

        self.assertEqual(200, form_response.status_code)
        self.assertEqual(
            form_errors,
            {
                "uuid": ["This field is required."],
                "producttype_uuid": ["This field is required."],
            },
        )

    # local products
    def test_create_local_product(self):
        response = self.app.get(
            reverse("admin:products_product_add"),
            user=self.user,
        )

        form = response.forms["product_form"]
        form["product_source"] = ProductSourceChoices.local
        form["name"] = "Test product"
        form["price"] = "10"
        form["producttype_uuid"] = ""
        form_response = form.submit()

        self.assertRedirects(
            form_response,  # pyright: ignore[reportArgumentType]
            reverse("admin:products_product_changelist"),
            fetch_redirect_response=False,
        )

        product = Product.objects.last()

        assert product is not None

        self.assertEqual(product.name, "Test product")
        self.assertEqual(product.price, Decimal(10))
        self.assertIsNone(product.producttype_uuid)

    def test_update_local_product(self):
        product = ProductFactory.create(name="Product")
        response = self.app.get(
            reverse("admin:products_product_change", kwargs={"object_id": product.pk}),
            user=self.user,
        )

        form = response.forms["product_form"]
        form["name"] = "Updated product"
        form["price"] = "10"
        form_response = form.submit()

        self.assertRedirects(
            form_response,  # pyright: ignore[reportArgumentType]
            reverse("admin:products_product_changelist"),
            fetch_redirect_response=False,
        )

        product = Product.objects.last()

        assert product is not None

        self.assertEqual(product.name, "Updated product")
        self.assertEqual(product.price, Decimal(10))
        self.assertIsNone(product.producttype_uuid)

    def test_create_local_product_with_producttype_uuid(self):
        response = self.app.get(
            reverse("admin:products_product_add"),
            user=self.user,
        )

        form = response.forms["product_form"]
        form["uuid"] = self.valid_producctype_uuid
        form["product_source"] = ProductSourceChoices.local
        form["name"] = "Test product"
        form["price"] = "10"
        form["producttype_uuid"] = self.valid_producctype_uuid
        form_response = form.submit()

        self.assertEqual(200, form_response.status_code)
        self.assertContains(
            form_response,  # pyright: ignore[reportArgumentType]
            _("Product type ID cannot be defined for local products."),
            html=True,
        )

    def test_create_local_product_name_required(self):
        response = self.app.get(
            reverse("admin:products_product_add"),
            user=self.user,
        )

        form = response.forms["product_form"]
        form["product_source"] = ProductSourceChoices.local
        form["name"] = ""
        form["price"] = "10"
        form["producttype_uuid"] = ""
        form_response = form.submit()

        form_errors = form_response.context["adminform"].errors

        self.assertEqual(200, form_response.status_code)
        self.assertEqual(form_errors, {"name": ["This field is required."]})

    def test_create_external_product_with_price(self):
        response = self.app.get(
            reverse("admin:products_product_add"),
            user=self.user,
        )

        form = response.forms["product_form"]
        form["product_source"] = ProductSourceChoices.open_product
        form["name"] = ""
        form["price"] = 10
        form["producttype_uuid"] = self.valid_producctype_uuid
        form_response = form.submit()
        self.assertEqual(200, form_response.status_code)
        self.assertContains(
            form_response,  # pyright: ignore[reportArgumentType]
            _(
                "Price cannot be blank and can only be set for local products and without "
                "a producttype ID."
            ),
            html=True,
        )

    def test_create_local_product_with_missing_price(self):
        response = self.app.get(
            reverse("admin:products_product_add"),
            user=self.user,
        )

        form = response.forms["product_form"]
        form["product_source"] = ProductSourceChoices.local
        form["name"] = "Invalid product"
        form["price"] = ""
        form["producttype_uuid"] = ""
        form_response = form.submit()

        form_errors = form_response.context["adminform"].errors

        self.assertEqual(200, form_response.status_code)
        self.assertEqual(form_errors, {"price": [_("This field is required.")]})

    def test_changelist_shows_checkmark_for_external_product(self):
        ProductFactory.create(
            product_source=ProductSourceChoices.open_product,
            producttype_uuid=self.valid_producctype_uuid,
            price=None,
        )

        response = self.app.get(
            reverse("admin:products_product_changelist"),
            user=self.user,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "icon-yes")  # pyright: ignore[reportArgumentType]

    def test_producttype_uuid_filter(self):
        external_product = ProductFactory.create(is_open_product=True)
        local_product = ProductFactory.create(
            product_source=ProductSourceChoices.local,
            producttype_uuid=None,
            name="Local product",
            price=Decimal(20),
        )

        with self.subTest(name="Request without query params"):
            response = self.app.get(
                reverse("admin:products_product_changelist", query={}),
                user=self.user,
            )

            self.assertContains(response, local_product.name, html=True)  # pyright: ignore[reportArgumentType]
            self.assertContains(response, external_product.name, html=True)  # pyright: ignore[reportArgumentType]

        with self.subTest(name="Using local product filter"):
            response = self.app.get(
                reverse(
                    "admin:products_product_changelist",
                    query={"is_external_product": "false"},
                ),
                user=self.user,
            )

            self.assertContains(response, local_product.name, html=True)  # pyright: ignore[reportArgumentType]
            self.assertNotContains(response, external_product.name, html=True)  # pyright: ignore[reportArgumentType]

        with self.subTest(name="Using External product filter"):
            response = self.app.get(
                reverse(
                    "admin:products_product_changelist",
                    query={"is_external_product": "true"},
                ),
                user=self.user,
            )

            self.assertContains(response, external_product.name, html=True)  # pyright: ignore[reportArgumentType]
            self.assertNotContains(response, local_product.name, html=True)  # pyright: ignore[reportArgumentType]


@disable_admin_mfa()
class ProducctypeChoicesViewTests(OFVCRMixin, WebTest):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.opt_service = OpenProductServiceFactory.create(for_test_docker_compose=True)
        cls.config = ProductConfiguration.get_solo()
        cls.config.open_product_service = cls.opt_service
        cls.config.save()

    def setUp(self):
        super().setUp()

        self.addCleanup(ProductConfiguration.clear_cache)

    def test_anonymous_user_does_not_have_access(self):
        response = self.app.get(reverse("admin:products_producttype_choices"))
        expected_redirect = furl(reverse("admin:login")).set(
            {"next": str(reverse("admin:products_producttype_choices"))}
        )

        self.assertRedirects(response, str(expected_redirect), target_status_code=302)

    def test_user_without_permissions(self):
        user = StaffUserFactory.create()
        self.app.get(
            reverse("admin:products_producttype_choices"), user=user, status=403
        )

    def test_view_returns_expected_data(self):
        user = StaffUserFactory.create(
            user_permissions=["products.add_product", "products.change_product"]
        )
        response = self.app.get(
            reverse("admin:products_producttype_choices"), user=user
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json,
            {
                "results": [
                    {
                        "value": "5d42a943-065a-46e7-8f17-54a5edbc88eb",
                        "label": "Identiteitskaart",
                    },
                    {
                        "value": "9903945d-b639-49da-85ed-7305817f47ad",
                        "label": "Parkeervergunning",
                    },
                ],
                "errors": [],
            },
        )

    def test_view_returns_expected_data_after_filters_applied(self):
        user = StaffUserFactory.create(
            user_permissions=["products.add_product", "products.change_product"]
        )
        url = furl(reverse("admin:products_producttype_choices")).set(
            {"naam__icontains": "rkee", "gepubliceerd": False}
        )
        response = self.app.get(url, user=user)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json,
            {
                "results": [
                    {
                        "value": "9903945d-b639-49da-85ed-7305817f47ad",
                        "label": "Parkeervergunning",
                    },
                ],
                "errors": [],
            },
        )

    def test_view_returns_client_errors(self):
        service = Service.objects.get()
        service.header_value = "wrong"
        service.save()

        self.config.open_product_service = service  # pyright: ignore[reportAttributeAccessIssue]
        self.config.save()

        user = StaffUserFactory.create(
            user_permissions=["products.add_product", "products.change_product"]
        )
        url = furl(reverse("admin:products_producttype_choices")).set(
            {"naam__icontains": "rkee", "gepubliceerd": False}
        )
        response = self.app.get(url, user=user)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json,
            {
                "results": [],
                "errors": [
                    _(
                        "There was an unknown problem retrieving the "
                        "producttype from Open Product. Please check the "
                        "service configuration."
                    )
                ],
            },
        )
