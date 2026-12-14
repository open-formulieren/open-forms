"""
Test that the PUT endpoint for forms validates its inputs.

Happy flow tests are in ``test_endpoints.py``, while this module focuses on specific
validation cases.
"""

import uuid

from django.test import override_settings, tag
from django.utils.translation import gettext as _

from rest_framework import serializers, status
from rest_framework.reverse import reverse
from rest_framework.test import APITestCase
from unittest_parametrize import ParametrizedTestCase, parametrize

from openforms.accounts.tests.factories import UserFactory
from openforms.authentication.base import BasePlugin as AuthenticationBasePlugin
from openforms.authentication.registry import Registry as AuthenticationRegistry
from openforms.payments.base import BasePlugin as PaymentBasePlugin
from openforms.payments.registry import Registry as PaymentRegistry
from openforms.plugins.tests.utils import patch_registry
from openforms.registrations.base import BasePlugin as RegistrationBasePlugin
from openforms.registrations.registry import Registry as RegistrationRegistry

from ..factories import FormFactory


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

    @override_settings(LANGUAGE_CODE="en")
    def test_first_step_cannot_be_marked_not_applicable(self):
        url = reverse("api:v3:form-detail", kwargs={"uuid": uuid.uuid4()})
        data = {
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": uuid.uuid4(),
                        "configuration": {"components": []},
                        "translations": {"nl": {"name": "Test"}},
                    },
                    "isApplicable": False,
                },
            ],
            "translations": {"nl": {"name": "Test form"}},
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        error = response.json()["invalidParams"][0]
        self.assertEqual(error["name"], "steps.0.isApplicable")
        self.assertEqual(error["code"], "invalid")
        self.assertEqual(error["reason"], "First form step must be applicable.")

    def test_form_definition_default_language_name_is_required(self):
        url = reverse("api:v3:form-detail", kwargs={"uuid": uuid.uuid4()})
        data = {
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": uuid.uuid4(),
                        "configuration": {"components": []},
                        "translations": {"nl": {"name": ""}},
                    },
                },
            ],
            "translations": {"nl": {"name": "Test form"}},
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        error = response.json()["invalidParams"][0]
        self.assertEqual(error["name"], "steps.0.formDefinition.translations.nl.name")
        self.assertEqual(error["code"], "blank")

    def test_validate_template_syntax_in_component_properties(self):
        # Assert that the supported formio component properties templates are validated.
        # The API endpoint must validate templates that lead to syntax errors.
        url = reverse("api:v3:form-detail", kwargs={"uuid": uuid.uuid4()})
        data = {
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": uuid.uuid4(),
                        "configuration": {
                            "components": [
                                # valid component definitions
                                {
                                    "type": "textfield",
                                    "key": "text1",
                                    "label": "text1",
                                    "description": "Simple {{ missingVariable }} print",
                                    "placeholder": 'Placeholder with date filter {{ now|date:"d-m-Y" }}',
                                },
                                {
                                    "label": "Field 1 value: {{ text1|default:'-' }}",
                                    "type": "fieldset",
                                    "key": "fieldset1",
                                    "components": [
                                        {
                                            "type": "textfield",
                                            "key": "text2",
                                            "label": '{% now "jS F Y H:i" %}',
                                        },
                                        {
                                            "type": "content",
                                            "key": "content",
                                            "html": "<p>{{ missingVariable }} hello</p>",
                                            # syntax errors in non-supported properties should be ignored
                                            "unvalidated": "{{ foo ",
                                        },
                                    ],
                                },
                                # syntax errors
                                {
                                    "type": "textfield",
                                    "key": "text3",
                                    "label": "text1",
                                    "description": "Broken {{ var {{ brokenNestedVar }} }}",
                                },
                                {
                                    "label": "{% load i18n %}",  # only builtins are exposed
                                    "type": "fieldset",
                                    "key": "fieldset2",
                                    "components": [
                                        {
                                            "type": "textfield",
                                            "key": "text4",
                                            "label": "{% bad_tag usage %}",
                                        },
                                    ],
                                },
                            ]
                        },
                        "translations": {"nl": {"name": "Test"}},
                    },
                },
            ],
            "translations": {"nl": {"name": "Test form"}},
        }

        response = self.client.put(url, data=data)

        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        errors = response.json()["invalidParams"]

        self.assertEqual(len(errors), 3)
        error_text3, error_fieldset, error_text4 = errors
        with self.subTest("text1 error"):
            self.assertEqual(error_text3["code"], "invalid-template-syntax")
            self.assertEqual(
                error_text3["name"],
                "steps.0.formDefinition.configuration.nonFieldErrors",
            )
            self.assertIn("text3", error_text3["reason"])

        with self.subTest("fieldset error"):
            self.assertEqual(error_fieldset["code"], "invalid-template-syntax")
            self.assertEqual(
                error_fieldset["name"],
                "steps.0.formDefinition.configuration.nonFieldErrors",
            )
            self.assertIn("fieldset2", error_fieldset["reason"])

        with self.subTest("text2 error"):
            self.assertEqual(error_text4["code"], "invalid-template-syntax")
            self.assertEqual(
                error_text4["name"],
                "steps.0.formDefinition.configuration.nonFieldErrors",
            )
            self.assertIn("text4", error_text4["reason"])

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
                    "translations": {
                        "en": {
                            "nextText": {"value": "Next"},
                            "previousText": {"value": "Previous"},
                            "saveText": {"value": "Save"},
                        },
                        "nl": {
                            "nextText": {"value": "Volgende"},
                            "previousText": {"value": "Vorige"},
                            "saveText": {"value": "Opslaan"},
                        },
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
            {
                "name": "steps.0.translations.nl.previousText",
                "code": "invalid",
                "reason": _("Not a valid string."),
            },
            {
                "name": "steps.0.translations.nl.saveText",
                "code": "invalid",
                "reason": _("Not a valid string."),
            },
            {
                "name": "steps.0.translations.nl.nextText",
                "code": "invalid",
                "reason": _("Not a valid string."),
            },
            {
                "name": "steps.0.translations.en.previousText",
                "code": "invalid",
                "reason": _("Not a valid string."),
            },
            {
                "name": "steps.0.translations.en.saveText",
                "code": "invalid",
                "reason": _("Not a valid string."),
            },
            {
                "name": "steps.0.translations.en.nextText",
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


class AlwaysInvalidSerializer(serializers.Serializer):
    def validate(self, attrs):
        raise serializers.ValidationError("always invalid", code="validation-test")


class GenericPluginOptionsValidationTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.admin_user = UserFactory.create(
            is_staff=True, user_permissions=("forms.change_form",)
        )

    def setUp(self) -> None:
        super().setUp()

        self.client.force_authenticate(user=self.admin_user)

    def test_it_runs_registration_options_serializer_validation(self):
        register = RegistrationRegistry()

        @register("test")
        class RegistrationPlugin(RegistrationBasePlugin):
            configuration_options = AlwaysInvalidSerializer

            def register_submission(self, submission, options):
                pass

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
                {"name": "Test", "key": "test", "backend": "test", "options": {}}
            ],
        }

        with patch_registry(register):
            response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        error = response.json()["invalidParams"][0]
        self.assertEqual(error["name"], "registrationBackends.0.options.nonFieldErrors")
        self.assertEqual(error["code"], "validation-test")

    def test_it_runs_payment_backend_options_serializer_validation(self):
        register = PaymentRegistry()

        @register("test")
        class PaymentPlugin(PaymentBasePlugin):
            configuration_options = AlwaysInvalidSerializer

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
            "payment": {"backend": "test", "options": {}},
        }

        with patch_registry(register):
            response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        error = response.json()["invalidParams"][0]
        self.assertEqual(error["name"], "payment.options.nonFieldErrors")
        self.assertEqual(error["code"], "validation-test")

    def test_it_runs_auth_backend_options_serializer_validation(self):
        register = AuthenticationRegistry()

        @register("test")
        class AuthenticationPlugin(AuthenticationBasePlugin):
            configuration_options = AlwaysInvalidSerializer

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
            "authBackends": [{"backend": "test", "options": {}}],
        }

        with patch_registry(register):
            response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        error = response.json()["invalidParams"][0]
        self.assertEqual(error["name"], "authBackends.0.options.nonFieldErrors")
        self.assertEqual(error["code"], "validation-test")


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

    def test_it_requires_html_and_text_templates_to_both_be_provided_or_empty(self):
        form = FormFactory.create()
        url = reverse("api:v3:form-detail", kwargs={"uuid": form.uuid})
        base_data = {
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
            "registrationBackends": [],
        }

        with self.subTest("specify only email subject"):
            email = {
                "name": "Email",
                "key": "email",
                "backend": "email",
                "options": {
                    "emailSubject": r"Subject only",
                    "toEmails": ["test@test.nl"],
                },
            }
            data = {**base_data, "registrationBackends": [email]}

            response = self.client.put(url, data=data)

            self.assertEqual(response.status_code, status.HTTP_200_OK)
            backend = form.registration_backends.get()
            self.assertEqual(backend.options["email_subject"], "Subject only")

        with self.subTest("specify both text and html content templates"):
            email = {
                "name": "Email",
                "key": "email",
                "backend": "email",
                "options": {
                    "emailContentTemplateHtml": "Custom HTML template",
                    "emailContentTemplateText": "Custom text template",
                    "toEmails": ["test@test.nl"],
                },
            }
            data = {**base_data, "registrationBackends": [email]}

            response = self.client.put(url, data=data)

            self.assertEqual(response.status_code, status.HTTP_200_OK)
            backend = form.registration_backends.get()
            self.assertEqual(
                backend.options["email_content_template_html"], "Custom HTML template"
            )
            self.assertEqual(
                backend.options["email_content_template_text"], "Custom text template"
            )

        with self.subTest("specify only html content templates"):
            email = {
                "name": "Email",
                "key": "email",
                "backend": "email",
                "options": {
                    "emailContentTemplateHtml": "Custom HTML template",
                    "toEmails": ["test@test.nl"],
                },
            }
            data = {**base_data, "registrationBackends": [email]}

            response = self.client.put(url, data=data)

            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            error = response.json()["invalidParams"][0]
            self.assertEqual(
                error["name"], "registrationBackends.0.options.nonFieldErrors"
            )
            self.assertEqual(error["code"], "required")
