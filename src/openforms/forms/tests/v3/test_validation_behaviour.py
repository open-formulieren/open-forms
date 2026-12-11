"""
Test that the PUT endpoint for forms validates its inputs.

Happy flow tests are in ``test_endpoints.py``, while this module focuses on specific
validation cases.
"""

import uuid

from rest_framework import status
from rest_framework.reverse import reverse
from rest_framework.test import APITestCase

from openforms.accounts.tests.factories import UserFactory


class EmailRegistrationOptionsValidationTests(APITestCase):
    """
    Tests related to the email registration backend.
    """

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.admin_user = UserFactory.create(
            is_staff=True, user_permissions=("forms.change_form",)
        )

    def setUp(self) -> None:
        super().setUp()

        self.client.force_authenticate(user=self.admin_user)

    def test_it_rejects_invalid_django_template_syntax(self):
        url = reverse("api:v3:form-detail", kwargs={"uuid": uuid.uuid4()})

        data = {
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": uuid.uuid4(),
                        "configuration": {"components": []},
                        "translations": {"nl": {"name": "Form definition 1"}},
                    },
                },
            ],
            "translations": {"nl": {"name": "Test form"}},
            "registrationBackends": [
                {
                    "name": "Email",
                    "key": "email",
                    "backend": "email",
                    "options": {
                        "attachFilesToEmail": None,
                        "emailSubject": r"Invalid template {{ _name }}",
                        "toEmails": ["test@email.nl"],
                    },
                }
            ],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        error = response.json()["invalidParams"][0]
        self.assertEqual(error["name"], "registrationBackends.0.options.emailSubject")
        self.assertEqual(error["code"], "syntax_error")
