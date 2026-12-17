from django.contrib.auth.models import Permission
from django.test import tag
from django.urls import reverse
from django.utils import translation

from rest_framework import status
from rest_framework.test import APITestCase

from openforms.accounts.tests.factories import StaffUserFactory, UserFactory
from openforms.forms.constants import FormTypeChoices

from .factories import FormDefinitionFactory, FormFactory, FormStepFactory


def assign_change_form_permissions(user) -> None:
    user.user_permissions.add(Permission.objects.get(codename="change_form"))
    user.is_staff = True
    user.save()


class FormsStepsAPITests(APITestCase):
    def test_steps_list_requires_logged_in_staff_user_with_permissions(self):
        form = FormFactory.create()
        url = reverse("api:form-steps-list", kwargs={"form_uuid_or_slug": form.uuid})

        with self.subTest("non staff user"):
            self.client.force_authenticate(user=UserFactory.create())

            response = self.client.get(url, format="json")

            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        with self.subTest("staff user with permissions"):
            self.client.force_authenticate(
                user=UserFactory.create(
                    user_permissions=("forms.change_form",), is_staff=True
                )
            )

            response = self.client.get(url, format="json")

            self.assertEqual(response.status_code, status.HTTP_200_OK)


class FormStepsAPIAccessControlTests(APITestCase):
    @tag("gh-6998")
    def test_detail_anonymous_user_can_access_detail_endpoint_of_single_step_form(self):
        single_page_form = FormFactory.create(
            generate_minimal_setup=True, type=FormTypeChoices.single_step
        )

        url = reverse(
            "api:form-steps-detail",
            kwargs={
                "form_uuid_or_slug": single_page_form.uuid,
                "uuid": single_page_form.formstep_set.get().uuid,
            },
        )
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)


class FormStepsAPITranslationTests(APITestCase):
    maxDiff = None

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.form = FormFactory.create()

        cls.form_definition = FormDefinitionFactory.create()

        with translation.override("en"):
            cls.form_step = FormStepFactory.create(
                form_definition__name="FormDef 001",
                form=cls.form,
                next_text="Next",
                previous_text="Previous",
                save_text="Save",
            )

        cls.user = StaffUserFactory.create(user_permissions=["change_form"])

    def test_detail_staff_show_translations(self):
        """
        Translations for all available languages should be returned for staff users, because they are relevant for the form design UI
        """
        self.client.force_authenticate(user=self.user)

        url = reverse(
            "api:form-steps-detail",
            kwargs={"form_uuid_or_slug": self.form.uuid, "uuid": self.form_step.uuid},
        )
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["translations"],
            {
                "en": {
                    "next_text": "Next",
                    "previous_text": "Previous",
                    "save_text": "Save",
                },
                "nl": {
                    "next_text": "",
                    "previous_text": "",
                    "save_text": "",
                },
            },
        )

    def test_detail_non_staff_cannot_access_detail_endpoint(self):
        url = reverse(
            "api:form-steps-detail",
            kwargs={"form_uuid_or_slug": self.form.uuid, "uuid": self.form_step.uuid},
        )
        user = UserFactory.create(user_permissions=["change_form"])
        self.client.force_login(user)
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertNotIn("translations", response.data)

    def test_detail_anonymous_user_cannot_access_detail_endpoint(self):
        url = reverse(
            "api:form-steps-detail",
            kwargs={"form_uuid_or_slug": self.form.uuid, "uuid": self.form_step.uuid},
        )
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertNotIn("translations", response.data)
