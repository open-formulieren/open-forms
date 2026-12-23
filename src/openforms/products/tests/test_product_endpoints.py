from uuid import uuid4

from rest_framework import status
from rest_framework.reverse import reverse, reverse_lazy
from rest_framework.test import APITestCase
from zgw_consumers.models import Service

from openforms.accounts.tests.factories import (
    StaffUserFactory,
    SuperUserFactory,
    UserFactory,
)
from openforms.utils.tests.vcr import OFVCRMixin

from ..constants import ProductSourceChoices
from ..models import ProductConfiguration
from .factories import OpenProductServiceFactory, ProductFactory


class ProductListEndpointTests(APITestCase):
    list_url = reverse_lazy("api:product-list")

    def test_auth_required(self):
        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_non_staff_user(self):
        user = UserFactory.create()
        assert user.is_staff is False
        self.client.force_authenticate(user=user)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_list_data_staff_user(self):
        product = ProductFactory.create(name="sample", price="10.00")
        user = StaffUserFactory.create()

        self.client.force_authenticate(user=user)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        response_data = response.json()
        self.assertEqual(
            response_data,
            [
                {
                    "uuid": str(product.uuid),
                    "url": f"http://testserver{reverse('api:product-detail', kwargs={'uuid': product.uuid})}",
                    "name": "sample",
                    "price": "10.00",
                    "information": "",
                    "productSource": ProductSourceChoices.local,
                }
            ],
        )


class ProductRetrieveEndpointTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.product = ProductFactory.create()
        cls.detail_url = reverse(
            "api:product-detail", kwargs={"uuid": cls.product.uuid}
        )

    def test_auth_required(self):
        response = self.client.get(self.detail_url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_non_staff_user(self):
        user = UserFactory.create()
        assert user.is_staff is False
        self.client.force_authenticate(user=user)

        response = self.client.get(self.detail_url)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_retrieve_staff_user(self):
        user = StaffUserFactory.create()

        self.client.force_authenticate(user=user)

        response = self.client.get(self.detail_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        response_data = response.json()
        self.assertEqual(
            response_data,
            {
                "uuid": str(self.product.uuid),
                "url": f"http://testserver{self.detail_url}",
                "name": self.product.name,
                "price": "15.00",
                "information": "",
                "productSource": ProductSourceChoices.local,
            },
        )

    def test_external_product(self):
        product_uuid = uuid4()
        product = ProductFactory.create(
            product_source=ProductSourceChoices.open_product,
            uuid=product_uuid,
            producttype_uuid=str(product_uuid),
            name="Open Product product",
            price=None,
        )
        product_url = reverse("api:product-detail", kwargs={"uuid": product_uuid})
        user = StaffUserFactory.create()

        self.client.force_authenticate(user=user)

        response = self.client.get(
            reverse("api:product-detail", kwargs={"uuid": product_uuid})
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        response_data = response.json()
        self.assertEqual(
            response_data,
            {
                "uuid": str(product_uuid),
                "url": f"http://testserver{product_url}",
                "name": product.name,
                "price": None,
                "information": "",
                "productSource": ProductSourceChoices.open_product,
            },
        )


class ProductTypeListViewTests(OFVCRMixin, APITestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.user = SuperUserFactory.create()
        cls.opt_service = OpenProductServiceFactory.create(for_test_docker_compose=True)
        cls.config = ProductConfiguration.get_solo()
        cls.config.open_product_service = cls.opt_service
        cls.config.save()

        cls.url = reverse("api:products:product-type-list")

    def setUp(self):
        super().setUp()

        self.addCleanup(ProductConfiguration.clear_cache)

    def test_auth_required(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_non_staff_user(self):
        user = UserFactory.create()
        assert user.is_staff is False
        self.client.force_authenticate(user=user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_user_without_change_permission(self):
        user = StaffUserFactory.create(user_permissions=["products.add_product"])
        self.client.force_authenticate(user=user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_product_type_list_is_retrieved(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.json(),
            [
                {
                    "value": "5d42a943-065a-46e7-8f17-54a5edbc88eb",
                    "label": "Identiteitskaart",
                },
                {
                    "value": "9903945d-b639-49da-85ed-7305817f47ad",
                    "label": "Parkeervergunning",
                },
            ],
        )

    def test_product_type_list_with_query_params(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.get(
            self.url,
            {
                "gepubliceerd": False,
                "doelgroep": "interne_organisatie",
                "naam__icontains": "park",
            },
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.json(),
            [
                {
                    "value": "9903945d-b639-49da-85ed-7305817f47ad",
                    "label": "Parkeervergunning",
                },
            ],
        )

    def test_external_api_error_returns_503(self):
        service = Service.objects.get()
        service.header_value = "wrong"
        service.save()

        self.config.open_product_service = service  # pyright: ignore[reportAttributeAccessIssue]
        self.config.save()

        self.client.force_authenticate(user=self.user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(
            response.json()["detail"],
            "There was an unknown problem retrieving the product type from the external "
            "source. Please check the service configuration.",
        )
