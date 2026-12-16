from django.urls import reverse
from django.utils import translation

from rest_framework import status
from rest_framework.test import APITestCase

from openforms.accounts.tests.factories import (
    StaffUserFactory,
    SuperUserFactory,
    UserFactory,
)

from .factories import FormDefinitionFactory, FormFactory, FormStepFactory


class FormDefinitionsAPITests(APITestCase):
    def test_list_anon(self):
        FormDefinitionFactory.create_batch(2)

        url = reverse("api:formdefinition-list")
        response = self.client.get(url, format="json")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_list(self):
        user = UserFactory.create()
        self.client.force_authenticate(user=user)

        FormDefinitionFactory.create_batch(2)

        url = reverse("api:formdefinition-list")
        response = self.client.get(url, format="json")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_no_write_methods_enabled(self):
        user = SuperUserFactory.create()
        self.client.force_authenticate(user=user)
        definition = FormDefinitionFactory.create()
        url = reverse("api:formdefinition-detail", kwargs={"uuid": definition.uuid})

        with self.subTest(method="patch"):
            response = self.client.patch(url)

            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

        with self.subTest(method="put"):
            response = self.client.put(url)

            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

        with self.subTest(method="delete"):
            response = self.client.delete(url)

            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

        with self.subTest(method="post", endpoint="list"):
            url = reverse("api:formdefinition-list")

            response = self.client.post(url)

            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_get_no_snakecase_camelcase_conversion(self):
        user = StaffUserFactory.create(user_permissions=["change_form"])
        self.client.force_authenticate(user=user)

        definition = FormDefinitionFactory.create(
            name="test form definition",
            slug="test-form-definition",
            configuration={
                "display": "form",
                "components": [
                    {
                        "key": "somekey",
                        "label": "somekey",
                        "type": "textfield",
                        "widget": {"time_24hr": True},
                    }
                ],
            },
        )

        url = reverse("api:formdefinition-detail", kwargs={"uuid": definition.uuid})
        response = self.client.get(url)

        self.assertEqual(status.HTTP_200_OK, response.status_code)

        date_component = response.json()["configuration"]["components"][0]

        self.assertIn("time_24hr", date_component["widget"])

    def test_used_in_forms_serializer_field(self):
        user = UserFactory.create()
        self.client.force_authenticate(user=user)
        form_step = FormStepFactory.create()
        url = reverse(
            "api:formdefinition-detail", args=(form_step.form_definition.uuid,)
        )
        form_url = reverse("api:form-detail", args=(form_step.form.uuid,))

        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        response_data = response.json()
        self.assertEqual(len(response_data["usedIn"]), 1)
        self.assertEqual(
            response_data["usedIn"][0]["url"], f"http://testserver{form_url}"
        )

    def test_filter_by_reusable(self):
        user = StaffUserFactory.create(user_permissions=["change_form"])
        self.client.force_authenticate(user=user)
        FormDefinitionFactory.create(is_reusable=False)
        fd2 = FormDefinitionFactory.create(is_reusable=True)
        url = reverse("api:formdefinition-list")

        response = self.client.get(url, {"is_reusable": "1"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        response_data = response.json()
        self.assertEqual(response_data["count"], 1)
        fd = response_data["results"][0]
        self.assertEqual(fd["uuid"], str(fd2.uuid))

    def test_filter_by_used_in(self):
        user = StaffUserFactory.create(user_permissions=["change_form"])
        self.client.force_authenticate(user=user)
        form_1 = FormFactory.create(generate_minimal_setup=True)
        FormFactory.create(generate_minimal_setup=True)
        url = reverse("api:formdefinition-list")

        response = self.client.get(url, {"used_in": form_1.uuid})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        response_data = response.json()
        self.assertEqual(response_data["count"], 1)
        fd = response_data["results"][0]
        self.assertEqual(
            fd["uuid"], str(form_1.formstep_set.get().form_definition.uuid)
        )


class FormDefinitionsAPITranslationTests(APITestCase):
    maxDiff = None

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        with translation.override("en"):
            cls.form_definition = FormDefinitionFactory.create(name="FormDefinition 1")

        cls.user = StaffUserFactory.create(user_permissions=["change_form"])

    def test_detail_staff_show_translations(self):
        """
        Translations for all available languages should be returned for staff users, because they are relevant for the form design UI
        """
        self.client.force_authenticate(user=self.user)

        url = reverse(
            "api:formdefinition-detail", kwargs={"uuid": self.form_definition.uuid}
        )
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["translations"],
            {
                "en": {
                    "name": "FormDefinition 1",
                },
                "nl": {
                    "name": "",
                },
            },
        )

    def test_detail_non_staff_no_translations(self):
        """
        Translations for different languages than the active language should not be returned for non-staff users
        """
        url = reverse(
            "api:formdefinition-detail", kwargs={"uuid": self.form_definition.uuid}
        )
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn("translations", response.data)
