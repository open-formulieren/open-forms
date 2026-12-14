from rest_framework import status
from rest_framework.reverse import reverse
from rest_framework.test import APITestCase

from openforms.accounts.tests.factories import UserFactory

from ..factories import FormFactory


class SubmissionCounterResetAccessControlTests(APITestCase):
    def test_requires_logged_in_user_with_change_form_permissions(self):
        form = FormFactory.create()
        bad_users = (
            UserFactory.create(),  # user without permissions
            UserFactory.create(is_staff=True),  # staff, but no permissions
            UserFactory.create(
                is_staff=True, user_permissions=("forms.add_form",)
            ),  # wrong permissions
        )
        endpoint = reverse(
            "api:v3:form-submission-counter-reset", kwargs={"uuid": form.uuid}
        )

        with self.subTest("anonynmous user"):
            response = self.client.post(endpoint)

            self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        for user in bad_users:
            self.client.force_authenticate(user=user)

            response = self.client.post(endpoint)

            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class SubmissionCounterResetTests(APITestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        cls.admin_user = UserFactory.create(
            is_staff=True, user_permissions=("forms.change_form",)
        )

    def setUp(self) -> None:
        super().setUp()

        self.client.force_authenticate(user=self.admin_user)

    def test_resetting_resets_back_to_zero(self):
        form = FormFactory.create(submission_counter=420)
        endpoint = reverse(
            "api:v3:form-submission-counter-reset", kwargs={"uuid": form.uuid}
        )

        response = self.client.post(endpoint)

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        form.refresh_from_db()
        self.assertEqual(form.submission_counter, 0)
