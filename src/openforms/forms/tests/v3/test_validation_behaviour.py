"""
Test that the PUT endpoint for forms validates its inputs.

Happy flow tests are in ``test_endpoints.py``, while this module focuses on specific
validation cases.
"""

import uuid

from django.test import tag
from django.utils.translation import gettext as _

from rest_framework import status
from rest_framework.reverse import reverse
from rest_framework.test import APITestCase
from unittest_parametrize import ParametrizedTestCase, parametrize

from openforms.accounts.tests.factories import UserFactory


class FormValidationTests(ParametrizedTestCase, APITestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.admin_user = UserFactory.create(
            is_staff=True, user_permissions=("forms.change_form",)
        )

    def setUp(self) -> None:
        super().setUp()

        self.client.force_authenticate(user=self.admin_user)

    @parametrize(
        ("property", "replacement", "error_code"),
        [
            ("slug", "", "blank"),
            ("translations.nl.name", "", "blank"),
        ],
    )
    def test_required_fields_for_form_creation(
        self, property: str, replacement: object, error_code: str
    ):
        url = reverse("api:v3:form-detail", kwargs={"uuid": uuid.uuid4()})
        minimal_data = {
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
        }
        # delete the property from the data and observe the validation error
        obj = minimal_data
        for bit in (bits := property.split("."))[:-1]:
            obj = obj[bit]
        obj[bits[-1]] = replacement

        response = self.client.put(url, data=minimal_data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        error = response.json()["invalidParams"][0]
        self.assertEqual(error["name"], property)
        self.assertEqual(error["code"], error_code)

    @parametrize(
        ("tag",),
        [
            "{% appointment_information %}",
            "{% payment_information %}",
        ],
    )
    def test_confirmation_email_templates_validates_required_tags(self, tag: str):
        url = reverse("api:v3:form-detail", kwargs={"uuid": uuid.uuid4()})
        minimal_data = {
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
            "confirmationEmailTemplate": {
                "translations": {
                    "nl": {
                        "subject": "Inzending ontvangen",
                        "content": """
                            {% confirmation_summary %}
                            {% appointment_information %}
                            {% payment_information %}
                        """.replace(tag, ""),
                    },
                }
            },
        }

        response = self.client.put(url, data=minimal_data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        error = response.json()["invalidParams"][0]
        self.assertEqual(
            error["name"], "confirmationEmailTemplate.translations.nl.content"
        )
        self.assertEqual(error["code"], "invalid")
        self.assertEqual(
            error["reason"],
            _("Missing required template-tag {tag}").format(tag=tag),
        )

    @tag("gh-1064")
    def test_submission_confirmation_template_validates_django_template_syntax(self):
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
            "translations": {
                "nl": {
                    "name": "Test form",
                    "submissionConfirmationTemplate": r"Invalid template {{ _name }}",
                }
            },
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        error = response.json()["invalidParams"][0]
        self.assertEqual(
            error["name"], "translations.nl.submissionConfirmationTemplate"
        )
        self.assertEqual(error["code"], "syntax_error")

    @parametrize(
        ("auth_backends", "auto_login_backend"),
        [
            ([{"backend": "digid", "options": {}}], "eherkenning"),
            ([], "digid"),
        ],
    )
    def test_auth_backend_and_auto_login_backend_configuration_must_be_consistent(
        self,
        auth_backends,
        auto_login_backend: str,
    ):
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
            "authBackends": auth_backends,
            "autoLoginAuthenticationBackend": auto_login_backend,
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        error = response.json()["invalidParams"][0]
        self.assertEqual(error["name"], "autoLoginAuthenticationBackend")
        self.assertEqual(error["code"], "invalid")

    def test_it_rejects_unknown_help_callout_page_display_options(self):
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
            "helpCalloutPage": {"display": "non_existing_choice"},
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        error = response.json()["invalidParams"][0]
        self.assertEqual(error["name"], "helpCalloutPage.display")
        self.assertEqual(error["code"], "invalid_choice")

    def test_it_rejects_invalid_literal_translation_values(self):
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
            "translations": {
                "en": {
                    "name": "x" * 151,
                    "explanation_template": "",
                    "submission_confirmation_template": r"{{}}}",
                    "begin_text": {"value": "incorrect_value"},
                    "change_text": {"value": "incorrect_value"},
                    "confirm_text": {"value": "incorrect_value"},
                    "previous_text": {"value": "incorrect_value"},
                },
                "nl": {
                    "name": "x" * 151,
                    "explanation_template": "",
                    "submission_confirmation_template": r"{{}}}",
                    "begin_text": "correct",
                    "change_text": {"value": "incorrect_value"},
                    "confirm_text": {"value": "incorrect_value"},
                    "previous_text": "x" * 51,
                },
            },
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        invalid_params = response.json()["invalidParams"]
        expected_errors = [
            {
                "name": "translations.nl.name",
                "code": "max_length",
                "reason": _(
                    "Ensure this field has no more than {max_length} characters."
                ).format(max_length=150),
            },
            {
                "name": "translations.nl.changeText",
                "code": "invalid",
                "reason": _("Not a valid string."),
            },
            {
                "name": "translations.nl.confirmText",
                "code": "invalid",
                "reason": _("Not a valid string."),
            },
            {
                "name": "translations.nl.previousText",
                "code": "max_length",
                "reason": _(
                    "Ensure this field has no more than {max_length} characters."
                ).format(max_length=50),
            },
            {
                "name": "translations.nl.submissionConfirmationTemplate",
                "code": "syntax_error",
                "reason": "Empty variable tag on line 1",
            },
            {
                "name": "translations.en.name",
                "code": "max_length",
                "reason": _(
                    "Ensure this field has no more than {max_length} characters."
                ).format(max_length=150),
            },
            {
                "name": "translations.en.submissionConfirmationTemplate",
                "code": "syntax_error",
                "reason": "Empty variable tag on line 1",
            },
            {
                "name": "translations.en.beginText",
                "code": "invalid",
                "reason": _("Not a valid string."),
            },
            {
                "name": "translations.en.changeText",
                "code": "invalid",
                "reason": _("Not a valid string."),
            },
            {
                "name": "translations.en.confirmText",
                "code": "invalid",
                "reason": _("Not a valid string."),
            },
            {
                "name": "translations.en.previousText",
                "code": "invalid",
                "reason": _("Not a valid string."),
            },
        ]

        for error in expected_errors:
            with self.subTest(field=error["name"], code=error["code"]):
                self.assertIn(error, invalid_params)

        expected_valid = [
            "translations.en.explanation_template",
            "translations.nl.explanation_template",
            "translations.nl.begin_text",
        ]
        error_names = [err["name"] for err in invalid_params]
        for unexpected_error in expected_valid:
            with self.subTest(name=unexpected_error):
                self.assertNotIn(unexpected_error, error_names)


class AuthBackendOptionsValidationTests(APITestCase):
    """
    Tests related to the authentication registration backends.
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

    def test_digid_options_validate_valid_loa_enum_member(self):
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
            "auth_backends": [
                {
                    "backend": "digid",
                    "options": {"loa": "whatever"},
                }
            ],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        error = response.json()["invalidParams"][0]
        self.assertEqual(error["name"], "authBackends.0.options.loa")
        self.assertEqual(error["code"], "invalid_choice")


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
