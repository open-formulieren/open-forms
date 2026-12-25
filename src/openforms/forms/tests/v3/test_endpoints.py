import base64
import time
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from datetime import timedelta
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

from django.db import connections
from django.test import override_settings, tag
from django.urls import reverse
from django.utils import timezone
from django.utils.text import get_text_list
from django.utils.translation import gettext as _

from digid_eherkenning.choices import DigiDAssuranceLevels
from hypothesis import given, settings, strategies as st
from hypothesis.extra.django._impl import HypothesisTestCase as HypothesisMixin
from rest_framework import status
from rest_framework.response import Response
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase
from unittest_parametrize import ParametrizedTestCase, parametrize
from zgw_consumers.test.factories import ServiceFactory

from openforms.accounts.models import User
from openforms.accounts.tests.factories import UserFactory
from openforms.appointments.models import AppointmentsConfig
from openforms.config.tests.factories import ThemeFactory
from openforms.contrib.customer_interactions.tests.factories import (
    CustomerInteractionsAPIGroupConfigFactory,
)
from openforms.contrib.haal_centraal.models import BRPPersonenRequestOptions
from openforms.data_removal.constants import RemovalMethods
from openforms.payments.contrib.worldline.tests.factories import (
    WorldlineMerchantFactory,
)
from openforms.prefill.contrib.customer_interactions.constants import (
    PLUGIN_IDENTIFIER as COMMUNICATION_PREFERENCES_PLUGIN_IDENTIFIER,
)
from openforms.prefill.contrib.demo.plugin import DemoPrefill
from openforms.prefill.tests.utils import (
    get_test_register as get_test_prefill_registry,
    patch_prefill_registry,
)
from openforms.products.constants import ProductSourceChoices
from openforms.products.tests.factories import ProductFactory
from openforms.tests.search_strategies import no_null_byte_characters
from openforms.typing import JSONObject
from openforms.utils.tests.feature_flags import enable_feature_flag
from openforms.variables.constants import (
    DataMappingTypes,
    FormVariableDataTypes,
    FormVariableSources,
    ServiceFetchMethods,
)
from openforms.variables.tests.factories import ServiceFetchConfigurationFactory

from ...api.v3.serializers import FormSerializer
from ...constants import (
    FormTypeChoices,
    HelpCalloutPageDisplayChoices,
    LogicActionTypes,
    StatementCheckboxChoices,
    SubmissionAllowedChoices,
)
from ...models import (
    Form,
    FormAuthenticationBackend,
    FormDefinition,
    FormLogic,
    FormRegistrationBackend,
    FormVariable,
)
from ...tests.factories import (
    CategoryFactory,
    FormDefinitionFactory,
    FormFactory,
    FormLogicFactory,
    FormStepFactory,
)


class FormEndpointTests(HypothesisMixin, APITestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        cls.admin_user = UserFactory.create(
            is_staff=True, user_permissions=("forms.change_form",)
        )

    def setUp(self) -> None:
        super().setUp()

        # hypothesis tests have a different life cycle and the client is not available
        # during setup
        if hasattr(self, "client"):
            self.client.force_authenticate(user=self.admin_user)

    def test_create_minimal_form(self):
        form_definition_uuid = uuid4()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Form.objects.count(), 1)
        form = Form.objects.get()

        self.assertEqual(form.name, "Create form")
        self.assertEqual(form.slug, "create-form")

        with self.subTest("formio config is kept as-is"):
            fd = FormDefinition.objects.get()
            self.assertEqual(
                fd.configuration,
                {
                    "components": [
                        {
                            "type": "textfield",
                            "key": "component1",
                            "label": "component1",
                            "hidden": False,
                            "clearOnHide": True,
                        },
                    ],
                },
            )

    @settings(deadline=500)  # big database transaction and lots of validation happening
    @given(
        maintenance_mode=...,
        help_callout_page_display=st.sampled_from(list(HelpCalloutPageDisplayChoices)),
        with_help_dialog_image=...,
    )
    def test_create_detailed_form(
        self,
        maintenance_mode: bool,
        help_callout_page_display: HelpCalloutPageDisplayChoices,
        with_help_dialog_image: bool,
    ):
        """
        Assert that the properties in the body are supported in the endpoint.
        """
        self.client.force_authenticate(user=self.admin_user)
        product = ProductFactory.create()
        category = CategoryFactory.create()
        theme = ThemeFactory.create()
        form_definition_uuid = str(uuid4())
        merchant = WorldlineMerchantFactory.create(pspid="wordline-merchant")
        activate_on = timezone.now() + timedelta(days=1)
        deactivate_on = timezone.now() + timedelta(days=2)
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "internalName": "Create form internal",
            "internalRemarks": "This form is used for xyz",
            "translationEnabled": True,
            "authBackends": [
                {
                    "backend": "digid",
                    "options": {
                        "loa": DigiDAssuranceLevels.substantial,
                        "some_unknown_attribute": "should be removed",
                    },
                }
            ],
            "autoLoginAuthenticationBackend": "digid",
            "registrationBackends": [
                {
                    "name": "Email registration",
                    "key": "email-fu",
                    "backend": "email",
                    "options": {
                        "to_emails": ["foo@example.com"],
                    },
                }
            ],
            "payment": {
                "backend": "worldline",
                "options": {
                    "merchant": merchant.pspid,
                    "variant": "Form v3 payments",
                    "descriptorTemplate": "{{ foo }}",
                },
            },
            "priceVariableKey": "price",
            "product": product.uuid,
            "slug": "create-form",
            "type": FormTypeChoices.regular,
            "category": category.uuid,
            "theme": theme.uuid,
            "showProgressIndicator": True,
            "showSummaryProgress": True,
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "isReusable": True,
                        "loginRequired": True,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                                {
                                    "type": "textfield",
                                    "key": "component2",
                                    "label": "component2",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                }
            ],
            "variables": [
                {
                    "name": "extra_var",
                    "key": "extra_var",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.string,
                },
                {
                    "name": "extra_var_2",
                    "key": "extra_var_2",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.string,
                },
                {
                    "name": "price",
                    "key": "price",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.float,
                    "initialValue": 10,
                },
            ],
            "maintenanceMode": maintenance_mode,
            "active": True,
            "activateOn": activate_on.isoformat(),
            "deactivateOn": deactivate_on.isoformat(),
            "isDeleted": False,
            "submissionAllowed": SubmissionAllowedChoices.yes,
            "submissionLimit": 10,
            "submissionCounter": 0,
            "suspensionAllowed": True,
            "askPrivacyConsent": StatementCheckboxChoices.required,
            "askStatementOfTruth": StatementCheckboxChoices.required,
            "submissionsRemovalOptions": {
                "successfulSubmissionsRemovalLimit": 10,
                "successfulSubmissionsRemovalMethod": RemovalMethods.delete_permanently,
                "incompleteSubmissionsRemovalLimit": 5,
                "incompleteSubmissionsRemovalMethod": RemovalMethods.delete_permanently,
                "erroredSubmissionsRemovalLimit": 20,
                "erroredSubmissionsRemovalMethod": RemovalMethods.delete_permanently,
                "allSubmissionsRemovalLimit": 30,
            },
            "confirmationEmailTemplate": {
                "translations": {
                    "en": {
                        "subject": "Submission received",
                        "content": "{% confirmation_summary %} {% appointment_information %} {% payment_information %}",
                        "cosign_subject": "Cosign submission received",
                        "cosign_content": "{% confirmation_summary %} {% appointment_information %} {% payment_information %} {% cosign_information %}",
                    },
                    "nl": {
                        "subject": "Inzending ontvangen",
                        "content": "{% confirmation_summary %} {% appointment_information %} {% payment_information %}",
                        "cosign_subject": "Cosign inzending ontvangen",
                        "cosign_content": "{% confirmation_summary %} {% appointment_information %} {% payment_information %} {% cosign_information %}",
                    },
                }
            },
            "sendConfirmationEmail": True,
            "displayMainWebsiteLink": True,
            "includeConfirmationPageContentInPdf": True,
            "translations": {
                "en": {
                    "name": "Create form",
                    "beginText": "start",
                    "previousText": "previous",
                    "changeText": "change",
                    "confirmText": "confirm",
                    "submissionConfirmationTemplate": "Have a cookie",
                    "introductionPageContent": "You can ask for cookies here",
                    "explanationTemplate": "Get ready to ask for some cookies",
                    "helpDialogContent": "help information",
                },
                "nl": {
                    "name": "Create formulier",
                    "beginText": "start",
                    "previousText": "vorige",
                    "changeText": "wijzigen",
                    "confirmText": "bevestigen",
                    "submissionConfirmationTemplate": "Neem een koekje",
                    "introductionPageContent": "Je kan hier voor koekjes vragen",
                    "explanationTemplate": "Wees klaar om voor koekjes te vragen",
                    "helpDialogContent": "hulpinformatie",
                },
            },
            "helpCalloutPage": {"display": help_callout_page_display},
            "helpDialog": {
                "content": "Hello there",
                "image": base64.b64encode(
                    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02"
                    b"\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00\x00\x04\x00\x01"
                    b"\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
                ).decode("ascii")
                if with_help_dialog_image
                else "",
            },
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": {"==": [{"var": "component1"}, "foo"]},
                    "actions": [
                        {
                            "component": "component2",
                            "action": {
                                "type": "property",
                                "property": {"type": "bool", "value": "hidden"},
                                "value": "",
                                "state": True,
                            },
                        }
                    ],
                },
            ],
            "brpPersonenRequestOptions": {
                "brpPersonenPurposeLimitationHeaderValue": "Foo",
                "brpPersonenProcessingHeaderValue": "Bar",
            },
        }

        response = self.client.put(url, data=data, headers={"Accept-Language": "nl"})

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Form.objects.count(), 1)
        form = Form.objects.get()
        self.addCleanup(
            lambda: (
                form.help_dialog_image.storage.delete(name)
                if (name := form.help_dialog_image.name)
                else None
            )
        )

        self.assertEqual(form.name_en, "Create form")
        self.assertEqual(form.name_nl, "Create formulier")
        self.assertEqual(form.internal_name, "Create form internal")
        self.assertEqual(form.internal_remarks, "This form is used for xyz")
        self.assertTrue(form.login_required)
        self.assertTrue(form.translation_enabled)

        self.assertEqual(form.type, FormTypeChoices.regular)
        self.assertEqual(form.slug, "create-form")
        self.assertEqual(form.help_callout_page_display, help_callout_page_display)

        # help dialog
        self.assertEqual(form.help_dialog_content_en, "help information")
        self.assertEqual(form.help_dialog_content_nl, "hulpinformatie")
        if with_help_dialog_image:
            self.assertNotEqual(form.help_dialog_image, "")
            name = form.help_dialog_image.name
            self.assertTrue(name.endswith(".png"))
            self.assertTrue(form.help_dialog_image.storage.exists(name))
        else:
            self.assertEqual(form.help_dialog_image, "")

        # product
        self.assertEqual(form.product, product)

        # category
        category = form.category
        self.assertEqual(form.category, category)

        # theme
        theme = form.theme
        self.assertEqual(form.theme, theme)

        # form step
        form_step = form.formstep_set.get()
        self.assertEqual(form_step.order, 0)
        self.assertEqual(form_step.slug, "step-1")

        # step form definition
        form_definition = form_step.form_definition
        self.assertEqual(str(form_definition.uuid), form_definition_uuid)
        self.assertTrue(form_definition.is_reusable)
        self.assertTrue(form_definition.login_required)
        self.assertEqual(
            form_definition.configuration,
            {
                "components": [
                    {
                        "type": "textfield",
                        "key": "component1",
                        "label": "component1",
                        "hidden": False,
                        "clearOnHide": True,
                    },
                    {
                        "type": "textfield",
                        "key": "component2",
                        "label": "component2",
                        "hidden": False,
                        "clearOnHide": True,
                    },
                ],
            },
        )
        self.assertEqual(form_definition.name_nl, "Form configuratie 1")
        self.assertEqual(form_definition.name_en, "Form configuration 1")

        # variables
        variables = form.formvariable_set.order_by("source", "key")
        self.assertEqual(variables.count(), 5)

        ## Component variables
        self.assertEqual(variables[0].name, "component1")
        self.assertEqual(variables[0].key, "component1")
        self.assertEqual(variables[0].form_definition, form_definition)
        self.assertEqual(variables[0].data_type, FormVariableDataTypes.string)
        self.assertEqual(variables[0].source, FormVariableSources.component)
        self.assertEqual(variables[1].name, "component2")
        self.assertEqual(variables[1].key, "component2")
        self.assertEqual(variables[1].form_definition, form_definition)
        self.assertEqual(variables[1].data_type, FormVariableDataTypes.string)
        self.assertEqual(variables[1].source, FormVariableSources.component)

        ## User defined variables
        self.assertEqual(variables[2].name, "extra_var")
        self.assertEqual(variables[2].key, "extra_var")
        self.assertIsNone(variables[2].form_definition)
        self.assertEqual(variables[2].data_type, FormVariableDataTypes.string)
        self.assertEqual(variables[2].source, FormVariableSources.user_defined)
        self.assertEqual(variables[3].name, "extra_var_2")
        self.assertEqual(variables[3].key, "extra_var_2")
        self.assertIsNone(variables[3].form_definition)
        self.assertEqual(variables[3].data_type, FormVariableDataTypes.string)
        self.assertEqual(variables[3].source, FormVariableSources.user_defined)

        # authentication options
        self.assertEqual(form.auto_login_authentication_backend, "digid")
        authentication_backend = FormAuthenticationBackend.objects.get()
        self.assertEqual(authentication_backend.backend, "digid")
        self.assertEqual(
            authentication_backend.options, {"loa": DigiDAssuranceLevels.substantial}
        )

        # registration backends
        registration_backend = FormRegistrationBackend.objects.get()
        self.assertEqual(form.registration_backends.get(), registration_backend)
        self.assertEqual(registration_backend.name, "Email registration")
        self.assertEqual(registration_backend.key, "email-fu")
        self.assertEqual(registration_backend.backend, "email")
        self.assertEqual(
            registration_backend.options,
            {
                "to_emails": ["foo@example.com"],
                "attach_files_to_email": None,
            },
        )

        # payment options
        self.assertEqual(form.payment_required, True)
        self.assertEqual(form.payment_backend, "worldline")
        self.assertEqual(
            form.payment_backend_options,
            {
                "merchant": merchant.pspid,
                "variant": "Form v3 payments",
                "descriptor_template": "{{ foo }}",
            },
        )
        self.assertEqual(form.price_variable_key, "price")

        self.assertTrue(form.show_progress_indicator)
        self.assertTrue(form.show_summary_progress)
        self.assertEqual(form.maintenance_mode, maintenance_mode)
        self.assertTrue(form.active)
        self.assertEqual(form.activate_on, activate_on)
        self.assertEqual(form.deactivate_on, deactivate_on)
        self.assertFalse(form._is_deleted)
        self.assertEqual(form.submission_confirmation_template, "Neem een koekje")
        self.assertEqual(
            form.introduction_page_content, "Je kan hier voor koekjes vragen"
        )
        self.assertEqual(
            form.explanation_template, "Wees klaar om voor koekjes te vragen"
        )
        self.assertEqual(form.submission_allowed, SubmissionAllowedChoices.yes)
        self.assertEqual(form.submission_limit, 10)
        self.assertEqual(form.submission_counter, 0)
        self.assertTrue(form.suspension_allowed)
        self.assertEqual(form.ask_privacy_consent, StatementCheckboxChoices.required)
        self.assertEqual(form.ask_statement_of_truth, StatementCheckboxChoices.required)
        self.assertEqual(form.successful_submissions_removal_limit, 10)
        self.assertEqual(
            form.successful_submissions_removal_method,
            RemovalMethods.delete_permanently,
        )
        self.assertEqual(form.incomplete_submissions_removal_limit, 5)
        self.assertEqual(
            form.incomplete_submissions_removal_method,
            RemovalMethods.delete_permanently,
        )
        self.assertEqual(form.errored_submissions_removal_limit, 20)
        self.assertEqual(
            form.errored_submissions_removal_method, RemovalMethods.delete_permanently
        )
        self.assertEqual(form.all_submissions_removal_limit, 30)
        self.assertTrue(form.send_confirmation_email)
        self.assertTrue(form.display_main_website_link)
        self.assertTrue(form.include_confirmation_page_content_in_pdf)

        # confirmation email
        confirmation_email_template = form.confirmation_email_template
        assert confirmation_email_template, "No confirmation email coupled to form"
        self.assertEqual(confirmation_email_template.subject_en, "Submission received")
        self.assertEqual(
            confirmation_email_template.content_en,
            "{% confirmation_summary %} {% appointment_information %} {% payment_information %}",
        )
        self.assertEqual(
            confirmation_email_template.cosign_subject_en, "Cosign submission received"
        )
        self.assertEqual(
            confirmation_email_template.cosign_content_en,
            "{% confirmation_summary %} {% appointment_information %} {% payment_information %} {% cosign_information %}",
        )
        self.assertEqual(confirmation_email_template.subject_nl, "Inzending ontvangen")
        self.assertEqual(
            confirmation_email_template.content_nl,
            "{% confirmation_summary %} {% appointment_information %} {% payment_information %}",
        )
        self.assertEqual(
            confirmation_email_template.cosign_subject_nl, "Cosign inzending ontvangen"
        )
        self.assertEqual(
            confirmation_email_template.cosign_content_nl,
            "{% confirmation_summary %} {% appointment_information %} {% payment_information %} {% cosign_information %}",
        )

        # translations
        self.assertEqual(form.begin_text_en, "start")
        self.assertEqual(form.previous_text_en, "previous")
        self.assertEqual(form.change_text_en, "change")
        self.assertEqual(form.confirm_text_en, "confirm")
        self.assertEqual(form.submission_confirmation_template_en, "Have a cookie")
        self.assertEqual(
            form.introduction_page_content_en, "You can ask for cookies here"
        )
        self.assertEqual(
            form.explanation_template_en, "Get ready to ask for some cookies"
        )
        self.assertEqual(form.help_dialog_content_en, "help information")

        self.assertEqual(form.begin_text_nl, "start")
        self.assertEqual(form.previous_text_nl, "vorige")
        self.assertEqual(form.change_text_nl, "wijzigen")
        self.assertEqual(form.confirm_text_nl, "bevestigen")
        self.assertEqual(form.submission_confirmation_template_nl, "Neem een koekje")
        self.assertEqual(
            form.introduction_page_content_nl, "Je kan hier voor koekjes vragen"
        )
        self.assertEqual(
            form.explanation_template_nl, "Wees klaar om voor koekjes te vragen"
        )
        self.assertEqual(form.help_dialog_content_nl, "hulpinformatie")

        # logic rules
        self.assertEqual(form.formlogic_set.count(), 1)

        # advanced configuration
        brp_personen_request_options = BRPPersonenRequestOptions.objects.get()
        self.assertEqual(brp_personen_request_options.form, form)
        self.assertEqual(
            brp_personen_request_options.brp_personen_purpose_limitation_header_value,
            "Foo",
        )
        self.assertEqual(
            brp_personen_request_options.brp_personen_processing_header_value, "Bar"
        )

    def test_create_single_step_form_with_registrations_and_confirmation_template(self):
        form_definition_uuid = str(uuid4())
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "internalName": "Create form internal",
            "registrationBackends": [
                {
                    "name": "Email registration",
                    "key": "email-fu",
                    "backend": "email",
                    "options": {
                        "to_emails": ["foo@example.com"],
                    },
                }
            ],
            "slug": "create-form",
            "type": FormTypeChoices.single_step,
            "submission_allowed": SubmissionAllowedChoices.yes,
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "isReusable": True,
                        "loginRequired": False,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                }
            ],
            "confirmationEmailTemplate": {
                "translations": {
                    "en": {
                        "subject": "Submission received",
                        "content": "{% confirmation_summary %} {% appointment_information %} {% payment_information %}",
                        "cosign_subject": "Cosign submission received",
                        "cosign_content": "{% confirmation_summary %} {% appointment_information %} {% payment_information %} {% cosign_information %}",
                    },
                    "nl": {
                        "subject": "Inzending ontvangen",
                        "content": "{% confirmation_summary %} {% appointment_information %} {% payment_information %}",
                        "cosign_subject": "Cosign inzending ontvangen",
                        "cosign_content": "{% confirmation_summary %} {% appointment_information %} {% payment_information %} {% cosign_information %}",
                    },
                }
            },
            "sendConfirmationEmail": True,
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Form.objects.count(), 1)
        form = Form.objects.get()

        # registration backends
        registration_backend = FormRegistrationBackend.objects.get()
        self.assertEqual(form.registration_backends.get(), registration_backend)
        self.assertEqual(registration_backend.name, "Email registration")
        self.assertEqual(registration_backend.key, "email-fu")
        self.assertEqual(registration_backend.backend, "email")
        self.assertEqual(
            registration_backend.options,
            {
                "to_emails": ["foo@example.com"],
                "attach_files_to_email": None,
            },
        )

        # confirmation email
        confirmation_email_template = form.confirmation_email_template
        assert confirmation_email_template, "No confirmation email coupled to form"
        self.assertEqual(confirmation_email_template.subject_en, "Submission received")
        self.assertEqual(
            confirmation_email_template.content_en,
            "{% confirmation_summary %} {% appointment_information %} {% payment_information %}",
        )
        self.assertEqual(
            confirmation_email_template.cosign_subject_en, "Cosign submission received"
        )
        self.assertEqual(
            confirmation_email_template.cosign_content_en,
            "{% confirmation_summary %} {% appointment_information %} {% payment_information %} {% cosign_information %}",
        )
        self.assertEqual(confirmation_email_template.subject_nl, "Inzending ontvangen")
        self.assertEqual(
            confirmation_email_template.content_nl,
            "{% confirmation_summary %} {% appointment_information %} {% payment_information %}",
        )
        self.assertEqual(
            confirmation_email_template.cosign_subject_nl, "Cosign inzending ontvangen"
        )
        self.assertEqual(
            confirmation_email_template.cosign_content_nl,
            "{% confirmation_summary %} {% appointment_information %} {% payment_information %} {% cosign_information %}",
        )

    def test_create_reuse_existing_definition(self):
        form_definition = FormDefinitionFactory.create(
            name="Form definition",
            slug="form-definition",
            is_reusable=True,
            configuration={
                "components": [
                    {
                        "type": "textfield",
                        "key": "textfield",
                        "label": "textfield",
                    }
                ]
            },
        )

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(form_definition.uuid),
                        "isReusable": True,
                        "loginRequired": True,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                                {
                                    "type": "textfield",
                                    "key": "component2",
                                    "label": "component2",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                }
            ],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Form.objects.count(), 1)
        form = Form.objects.get()

        # form step
        form_step = form.formstep_set.get()
        self.assertEqual(form_step.order, 0)
        self.assertEqual(form_step.slug, "step-1")

        # step form definition
        self.assertEqual(form_step.form_definition, form_definition)
        form_definition.refresh_from_db()
        self.assertEqual(str(form_definition.uuid), str(form_definition.uuid))
        self.assertTrue(form_definition.is_reusable)
        self.assertTrue(form_definition.login_required)
        self.assertEqual(
            form_definition.configuration,
            {
                "components": [
                    {
                        "type": "textfield",
                        "key": "component1",
                        "label": "component1",
                        "hidden": False,
                        "clearOnHide": True,
                    },
                    {
                        "type": "textfield",
                        "key": "component2",
                        "label": "component2",
                        "hidden": False,
                        "clearOnHide": True,
                    },
                ],
            },
        )
        self.assertEqual(FormDefinition.objects.count(), 1)

    def test_login_not_allowed_in_single_step_form_step(self):
        form_definition_uuid = str(uuid4())
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "internalName": "Create form internal",
            "slug": "create-form",
            "type": FormTypeChoices.single_step,
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "isReusable": True,
                        "loginRequired": True,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                }
            ],
            "active": True,
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(len(response_data["invalidParams"]), 1)
        self.assertEqual(response_data["code"], "invalid")
        self.assertEqual(response_data["invalidParams"][0]["name"], "nonFieldErrors")
        self.assertEqual(
            response_data["invalidParams"][0]["reason"],
            _("Single step forms do not support authentication."),
        )

    def test_auth_backends_not_allowed_in_single_step_form(self):
        form_definition_uuid = str(uuid4())
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "internalName": "Create form internal",
            "slug": "create-form",
            "type": FormTypeChoices.single_step,
            "submission_allowed": SubmissionAllowedChoices.yes,
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "isReusable": True,
                        "loginRequired": False,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                }
            ],
            "active": True,
            "authBackends": [
                {
                    "backend": "digid",
                    "options": {"loa": DigiDAssuranceLevels.substantial},
                }
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(len(response_data["invalidParams"]), 1)
        self.assertEqual(response_data["code"], "invalid")
        self.assertEqual(response_data["invalidParams"][0]["name"], "nonFieldErrors")
        self.assertEqual(
            response_data["invalidParams"][0]["reason"],
            _("Single step forms do not support authentication."),
        )

    def test_submission_not_allowed_by_default_fails_in_single_step_form(self):
        form_definition_uuid = str(uuid4())
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "internalName": "Create form internal",
            "slug": "create-form",
            "type": FormTypeChoices.single_step,
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "isReusable": True,
                        "loginRequired": False,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                }
            ],
            "active": True,
            "submissionAllowed": SubmissionAllowedChoices.no_without_overview,
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(len(response_data["invalidParams"]), 1)
        self.assertEqual(response_data["code"], "invalid")
        self.assertEqual(response_data["invalidParams"][0]["name"], "nonFieldErrors")
        self.assertEqual(
            response_data["invalidParams"][0]["reason"],
            _("Submission must always be allowed in single step forms."),
        )

    def test_update_clears_existing_registration_backends(self):
        form = FormFactory.create(
            generate_minimal_setup=True,
            registration_backend="zgw-create-zaak",
        )
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(uuid4()),
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "registrationBackends": [
                {
                    "key": "email-fu",
                    "name": "Email registration backend",
                    "backend": "email",
                    "options": {"toEmails": ["booboo@example.com", "yogi@example.com"]},
                },
            ],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(Form.objects.count(), 1)
        form.refresh_from_db()

        registration_backend = FormRegistrationBackend.objects.get()
        self.assertEqual(form.registration_backends.get(), registration_backend)
        self.assertEqual(registration_backend.name, "Email registration backend")
        self.assertEqual(registration_backend.key, "email-fu")
        self.assertEqual(registration_backend.backend, "email")
        self.assertEqual(
            registration_backend.options,
            {
                "attach_files_to_email": None,
                "to_emails": ["booboo@example.com", "yogi@example.com"],
            },
        )

    def test_update_clears_existing_auth_backends(self):
        form = FormFactory.create(
            generate_minimal_setup=True,
            authentication_backend="demo",
        )
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(uuid4()),
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "authBackends": [
                {
                    "backend": "digid",
                    "options": {"loa": DigiDAssuranceLevels.substantial},
                }
            ],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(Form.objects.count(), 1)
        form.refresh_from_db()

        authentication_backend = FormAuthenticationBackend.objects.get()
        self.assertEqual(authentication_backend.backend, "digid")
        self.assertEqual(
            authentication_backend.options, {"loa": DigiDAssuranceLevels.substantial}
        )

    def test_update_form_with_auto_login_backend_and_missing_from_auth_backend(self):
        form = FormFactory.create(
            generate_minimal_setup=True,
            authentication_backend="demo",
        )
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(uuid4()),
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "autoLoginAuthenticationBackend": "digid",
            "authBackends": [],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        response_data = response.json()

        assert "invalidParams" in response_data
        self.assertEqual(len(response_data["invalidParams"]), 1)
        self.assertEqual(response_data["invalidParams"][0]["code"], "invalid")
        self.assertEqual(
            response_data["invalidParams"][0]["name"], "autoLoginAuthenticationBackend"
        )
        self.assertEqual(
            response_data["invalidParams"][0]["reason"],
            _(
                "The `auto_login_authentication_backend` must be one of the selected backends from `auth_backends`"
            ),
        )

    @enable_feature_flag("ENABLE_DEMO_PLUGINS")
    def test_create_form_without_configuration_options(self):
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "payment": {
                "backend": "demo",
                "options": {},
            },
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(uuid4()),
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Form.objects.count(), 1)
        form = Form.objects.get()

        self.assertEqual(form.payment_backend, "demo")

    def test_create_form_incorrect_request(self):
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "slug": "Create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(uuid4()),
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "translations": "foobar",
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Form.objects.count(), 0)
        response_data = response.json()
        assert "invalidParams" in response_data
        self.assertEqual(len(response_data["invalidParams"]), 1)
        self.assertEqual(response_data["invalidParams"][0]["code"], "invalid")
        self.assertEqual(
            response_data["invalidParams"][0]["name"], "translations.nonFieldErrors"
        )

    def test_create_incorrect_form_configuration(self):
        form_definition_uuid = str(uuid4())
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "steps": [
                {
                    "index": 1,
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "isReusable": True,
                        "loginRequired": True,
                        "configuration": {
                            "components": [["bogus", "data"]],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                }
            ],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response_data = response.json()
        assert "invalidParams" in response_data
        self.assertEqual(len(response_data["invalidParams"]), 1)
        self.assertEqual(response_data["invalidParams"][0]["code"], "not_a_dict")
        self.assertEqual(
            response_data["invalidParams"][0]["name"],
            "steps.0.formDefinition.configuration.components.0",
        )

    def test_create_regular_form_requires_at_least_one_step(self):
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "type": FormTypeChoices.regular,
            # see also #6213 which had a crash when saving forms without steps
            "steps": [],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        assert "invalidParams" in response_data
        self.assertEqual(len(response_data["invalidParams"]), 1)
        self.assertEqual(response_data["invalidParams"][0]["code"], "invalid")
        self.assertEqual(response_data["invalidParams"][0]["name"], "nonFieldErrors")
        self.assertEqual(
            response_data["invalidParams"][0]["reason"],
            _("At least one form step is required in a regular form."),
        )

    def test_create_appointment_form_requires_zero_steps(self):
        config = AppointmentsConfig.get_solo()
        config.plugin = "demo"
        config.save()

        self.addCleanup(AppointmentsConfig.clear_cache)

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "type": FormTypeChoices.appointment,
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": uuid4(),
                        "isReusable": True,
                        "loginRequired": True,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                }
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        assert "invalidParams" in response_data
        self.assertEqual(len(response_data["invalidParams"]), 1)
        self.assertEqual(response_data["invalidParams"][0]["code"], "invalid")
        self.assertEqual(response_data["invalidParams"][0]["name"], "nonFieldErrors")
        self.assertEqual(
            response_data["invalidParams"][0]["reason"],
            _("Form steps are not allowed in an appointment form."),
        )

    def test_create_single_step_form_requires_exactly_one_step(self):
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "type": FormTypeChoices.single_step,
            "steps": [],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        assert "invalidParams" in response_data
        self.assertEqual(len(response_data["invalidParams"]), 1)
        self.assertEqual(response_data["invalidParams"][0]["code"], "invalid")
        self.assertEqual(response_data["invalidParams"][0]["name"], "nonFieldErrors")
        self.assertEqual(
            response_data["invalidParams"][0]["reason"],
            _("Exactly one form step is required in a single step form."),
        )

    def test_create_appointment_form_with_appointment_plugin(self):
        config = AppointmentsConfig.get_solo()
        config.plugin = "demo"
        config.save()

        self.addCleanup(AppointmentsConfig.clear_cache)

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "type": FormTypeChoices.appointment,
            "steps": [],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Form.objects.count(), 1)

        form = Form.objects.get()

        self.assertEqual(form.name, "Create form")
        self.assertEqual(form.slug, "create-form")
        self.assertEqual(form.type, FormTypeChoices.appointment)

    def test_create_appointment_form_with_appointment_plugin_disabled(self):
        AppointmentsConfig.clear_cache()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "type": FormTypeChoices.appointment,
            "steps": [],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        assert "invalidParams" in response_data
        self.assertEqual(len(response_data["invalidParams"]), 1)
        self.assertEqual(response_data["invalidParams"][0]["code"], "invalid")
        self.assertEqual(response_data["invalidParams"][0]["name"], "type")
        self.assertEqual(
            response_data["invalidParams"][0]["reason"],
            _("Appointment forms require an appointment plugin to be configured."),
        )

    def test_incorrect_payment_backend_options(self):
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "payment": {
                "backend": "worldline",
                "options": {
                    "foo": "bar",
                },
            },
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(uuid4()),
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Form.objects.count(), 0)
        response_data = response.json()
        assert "invalidParams" in response_data
        self.assertEqual(len(response_data["invalidParams"]), 1)
        self.assertEqual(response_data["invalidParams"][0]["code"], "required")
        self.assertEqual(
            response_data["invalidParams"][0]["name"],
            "payment.options.merchant",
        )

    @settings(deadline=500)  # big database transaction and lots of validation happening
    @given(
        maintenance_mode=...,
        custom_literal=st.text(alphabet=no_null_byte_characters(), max_size=5),
        set_confirmation_email_template=...,
        help_callout_page_display=st.sampled_from(list(HelpCalloutPageDisplayChoices)),
    )
    def test_update_existing_form(
        self,
        maintenance_mode: bool,
        custom_literal: str,
        set_confirmation_email_template: bool,
        help_callout_page_display: HelpCalloutPageDisplayChoices,
    ):
        self.client.force_authenticate(user=self.admin_user)
        form = FormFactory.create(
            generate_minimal_setup=True,
            name="Create form",
            slug="create-form",
        )

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": str(form.uuid)},
        )
        data = {
            "translations": {
                "nl": {
                    "name": "Update form",
                    "beginText": custom_literal,
                    "previousText": custom_literal,
                    "changeText": custom_literal,
                    "confirmText": custom_literal,
                },
                "en": {
                    "name": "Update form",
                    "beginText": f"en: {custom_literal}",  # single literal update
                },
            },
            "slug": "update-form",
            "maintenanceMode": maintenance_mode,
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(uuid4()),
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "helpCalloutPage": {"display": help_callout_page_display},
            "brpPersonenRequestOptions": {
                "brpPersonenPurposeLimitationHeaderValue": "Foo",
                "brpPersonenProcessingHeaderValue": "Bar",
            },
        }
        if set_confirmation_email_template:
            data["confirmationEmailTemplate"] = {
                "translations": {
                    "en": {
                        "subject": "Submission received",
                        "content": "{% confirmation_summary %} {% appointment_information %} {% payment_information %}",
                        "cosign_subject": "Cosign submission received",
                        "cosign_content": "{% confirmation_summary %} {% appointment_information %} {% payment_information %} {% cosign_information %}",
                    },
                    "nl": {
                        "subject": "Inzending ontvangen",
                        "content": "{% confirmation_summary %} {% appointment_information %} {% payment_information %}",
                        "cosign_subject": "Cosign inzending ontvangen",
                        "cosign_content": "{% confirmation_summary %} {% appointment_information %} {% payment_information %} {% cosign_information %}",
                    },
                }
            }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(Form.objects.count(), 1)
        form.refresh_from_db()

        self.assertEqual(form.name, "Update form")
        self.assertEqual(form.slug, "update-form")
        self.assertEqual(form.maintenance_mode, maintenance_mode)

        with override_settings(LANGUAGE_CODE="nl"):
            self.assertEqual(form.begin_text, custom_literal.strip())
            self.assertEqual(form.previous_text, custom_literal.strip())
            self.assertEqual(form.change_text, custom_literal.strip())
            self.assertEqual(form.confirm_text, custom_literal.strip())

        with override_settings(LANGUAGE_CODE="en"):
            self.assertEqual(form.begin_text, f"en: {custom_literal}".strip())

        # help dialog / page
        self.assertEqual(form.help_callout_page_display, help_callout_page_display)

        # advanced configuration
        brp_personen_request_options = BRPPersonenRequestOptions.objects.get()
        self.assertEqual(brp_personen_request_options.form, form)
        self.assertEqual(
            brp_personen_request_options.brp_personen_purpose_limitation_header_value,
            "Foo",
        )
        self.assertEqual(
            brp_personen_request_options.brp_personen_processing_header_value, "Bar"
        )

        if set_confirmation_email_template:
            self.assertIsNotNone(form.confirmation_email_template)
        else:
            self.assertEqual(form.confirmation_email_template.subject, "")

    def test_update_soft_deleted_form(self):
        form = FormFactory.create(
            generate_minimal_setup=True,
            name="Create form",
            slug="create-form",
            active=True,
            deleted_=True,
        )

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": str(form.uuid)},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(uuid4()),
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(Form.objects.count(), 1)
        form.refresh_from_db()

        self.assertEqual(form.name, "Update form")
        self.assertEqual(form.slug, "update-form")
        self.assertTrue(form._is_deleted)

    def test_update_clears_existing_form_steps(self):
        form = FormFactory.create()
        FormStepFactory.create_batch(size=2, form=form)
        form_step_1_definition_uuid = uuid4()
        form_step_2_definition_uuid = uuid4()

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-2",
                    "formDefinition": {
                        "uuid": str(form_step_2_definition_uuid),
                        "isReusable": True,
                        "loginRequired": True,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 2",
                                "internalName": "Form configuration 2",
                            },
                            "nl": {
                                "name": "Form configuratie 2",
                                "internalName": "Form configuratie 2",
                            },
                        },
                    },
                },
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(form_step_1_definition_uuid),
                        "isReusable": False,
                        "loginRequired": False,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component2",
                                    "label": "component2",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                                {
                                    "type": "textfield",
                                    "key": "component3",
                                    "label": "component3",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(Form.objects.count(), 1)
        form.refresh_from_db()

        # form step
        form_steps = form.formstep_set.order_by("order")
        self.assertEqual(form_steps[0].order, 0)
        self.assertEqual(form_steps[0].slug, "step-2")
        self.assertEqual(form_steps[1].order, 1)
        self.assertEqual(form_steps[1].slug, "step-1")

        # step form definitions
        form_definition = form_steps[0].form_definition
        self.assertEqual(form_definition.uuid, form_step_2_definition_uuid)
        self.assertTrue(form_definition.is_reusable)
        self.assertTrue(form_definition.login_required)
        self.assertEqual(
            form_definition.configuration,
            {
                "components": [
                    {
                        "type": "textfield",
                        "key": "component1",
                        "label": "component1",
                        "hidden": False,
                        "clearOnHide": True,
                    },
                ],
            },
        )

        form_definition = form_steps[1].form_definition
        self.assertEqual(form_definition.uuid, form_step_1_definition_uuid)
        self.assertFalse(form_definition.is_reusable)
        self.assertFalse(form_definition.login_required)
        self.assertEqual(
            form_definition.configuration,
            {
                "components": [
                    {
                        "type": "textfield",
                        "key": "component2",
                        "label": "component2",
                        "hidden": False,
                        "clearOnHide": True,
                    },
                    {
                        "type": "textfield",
                        "key": "component3",
                        "label": "component3",
                        "hidden": False,
                        "clearOnHide": True,
                    },
                ],
            },
        )

    def test_update_reuse_existing_form_definition(self):
        # Generate an unrelated form with an existing form definition which will be reused
        existing_form_definition_uuid = uuid4()
        unrelated_form_step = FormStepFactory.create(
            form_definition__configuration={
                "components": [
                    {"key": "textfield", "type": "textfield", "label": "textfield"}
                ]
            },
            form_definition__is_reusable=True,
            form_definition__uuid=existing_form_definition_uuid,
        )

        existing_form_step = FormStepFactory.create()
        existing_form = existing_form_step.form

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": existing_form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(existing_form_definition_uuid),
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                                {
                                    "type": "textfield",
                                    "key": "component2",
                                    "label": "component2",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(Form.objects.count(), 2)
        existing_form.refresh_from_db()

        # form step
        form_step = existing_form.formstep_set.get()
        self.assertEqual(form_step.order, 0)
        self.assertEqual(form_step.slug, "step-1")

        # step form definition
        self.assertEqual(form_step.form_definition, unrelated_form_step.form_definition)
        self.assertEqual(
            form_step.form_definition.configuration,
            {
                "components": [
                    {
                        "type": "textfield",
                        "key": "component1",
                        "label": "component1",
                        "hidden": False,
                        "clearOnHide": True,
                    },
                    {
                        "type": "textfield",
                        "key": "component2",
                        "label": "component2",
                        "hidden": False,
                        "clearOnHide": True,
                    },
                ],
            },
        )
        self.assertEqual(FormDefinition.objects.count(), 1)

    def test_update_unique_form_step_form_definition(self):
        form = FormFactory.create()
        FormStepFactory.create_batch(size=2, form=form)
        new_form_definition_uuid = uuid4()

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "index": 2,
                    "slug": "step-2",
                    "formDefinition": {
                        "uuid": str(new_form_definition_uuid),
                        "isReusable": True,
                        "loginRequired": True,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                                {
                                    "type": "textfield",
                                    "key": "component2",
                                    "label": "component2",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
                {
                    "index": 1,
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(new_form_definition_uuid),
                        "isReusable": True,
                        "loginRequired": True,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                                {
                                    "type": "textfield",
                                    "key": "component2",
                                    "label": "component2",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        assert "invalidParams" in response_data
        self.assertEqual(len(response_data["invalidParams"]), 1)
        self.assertEqual(response_data["invalidParams"][0]["code"], "invalid")
        self.assertEqual(response_data["invalidParams"][0]["name"], "steps")
        self.assertEqual(
            response_data["invalidParams"][0]["reason"],
            _("Non-unique form step - form definition duplicate(s) detected."),
        )

        self.assertEqual(Form.objects.count(), 1)

    def test_update_unique_form_definition_keys_across_steps(self):
        form = FormFactory.create()

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "index": 2,
                    "slug": "step-2",
                    "formDefinition": {
                        "uuid": str(uuid4()),
                        "isReusable": True,
                        "loginRequired": True,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 2",
                                "internalName": "Form configuration 2",
                            },
                            "nl": {
                                "name": "Form configuratie 2",
                                "internalName": "Form configuratie 2",
                            },
                        },
                    },
                },
                {
                    "index": 1,
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(uuid4()),
                        "isReusable": False,
                        "loginRequired": False,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                                {
                                    "type": "textfield",
                                    "key": "component2",
                                    "label": "component2",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        assert "invalidParams" in response_data
        errors = response_data["invalidParams"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["code"], "invalid")
        self.assertEqual(errors[0]["name"], "steps")
        assert "reason" in errors[0]
        expected_error_message = _(
            "Detected duplicate keys in configuration: {errors}"
        ).format(
            errors=get_text_list(
                [
                    _('"{duplicate_key}" (in {paths})').format(
                        duplicate_key="component1",
                        paths="component1, component1",
                    )
                ],
                ", ",
            )
        )
        self.assertEqual(errors[0]["reason"], expected_error_message)

    @override_settings(LANGUAGE_CODE="en")
    def test_update_unique_form_definition_keys_one_step(self):
        form = FormFactory.create()
        form_definition_uuid = uuid4()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "index": 1,
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(form_definition_uuid),
                        "isReusable": False,
                        "loginRequired": False,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                                {
                                    "type": "textfield",
                                    "key": "component2",
                                    "label": "component2",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        assert "invalidParams" in response_data
        errors = response_data["invalidParams"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["code"], "invalid")
        self.assertEqual(
            errors[0]["name"],
            "steps.0.formDefinition.configuration.nonFieldErrors",
        )
        expected_error_message = (
            'Detected duplicate keys in configuration: "component1" (in component1, '
            "component1)"
        )
        self.assertEqual(errors[0]["reason"], expected_error_message)

    @override_settings(LANGUAGE_CODE="en")
    def test_update_unique_form_definition_keys_one_step_editgrid(self):
        form = FormFactory.create()
        form_definition_uuid = uuid4()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "index": 1,
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(form_definition_uuid),
                        "isReusable": False,
                        "loginRequired": False,
                        "configuration": {
                            "components": [
                                {
                                    "key": "repeatingGroup",
                                    "type": "editgrid",
                                    "label": "repeatingGroup",
                                    "groupLabel": "Item",
                                    "components": [
                                        {
                                            "type": "file",
                                            "key": "fileInRepeatingGroup1",
                                            "label": "fileInRepeatingGroup1",
                                            "file": {"type": []},
                                        },
                                        {
                                            "type": "file",
                                            "key": "fileInRepeatingGroup1",
                                            "label": "fileInRepeatingGroup1",
                                            "file": {"type": []},
                                        },
                                    ],
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        assert "invalidParams" in response_data
        errors = response_data["invalidParams"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["code"], "invalid")
        self.assertEqual(
            errors[0]["name"],
            "steps.0.formDefinition.configuration.nonFieldErrors",
        )
        expected_error_message = (
            'Detected duplicate keys in configuration: "fileInRepeatingGroup1" (in '
            "repeatingGroup > fileInRepeatingGroup1, repeatingGroup > "
            "fileInRepeatingGroup1)"
        )
        self.assertEqual(errors[0]["reason"], expected_error_message)

    def test_update_form_incorrect_request(self):
        form = FormFactory.create(
            generate_minimal_setup=True,
            name="Create form",
        )

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": str(form.uuid)},
        )
        data = {
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(uuid4()),
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "translations": "foobar",
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response_data = response.json()
        assert "invalidParams" in response_data
        self.assertEqual(len(response_data["invalidParams"]), 1)
        self.assertEqual(response_data["invalidParams"][0]["code"], "invalid")
        self.assertEqual(
            response_data["invalidParams"][0]["name"], "translations.nonFieldErrors"
        )

        self.assertEqual(Form.objects.count(), 1)
        form.refresh_from_db()
        self.assertEqual(form.name, "Create form")
        self.assertIsNone(form.previous_text_nl)
        self.assertIsNone(form.previous_text_en)
        self.assertIsNone(form.begin_text_nl)
        self.assertIsNone(form.begin_text_en)
        self.assertIsNone(form.change_text_nl)
        self.assertIsNone(form.change_text_en)
        self.assertIsNone(form.confirm_text_nl)
        self.assertIsNone(form.confirm_text_en)

    def test_inactive_form(self):
        form = FormFactory.create(
            generate_minimal_setup=True,
            name="Create form",
            slug="create-form",
            active=False,
        )

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": str(form.uuid)},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(uuid4()),
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(Form.objects.count(), 1)
        form.refresh_from_db()

        self.assertEqual(form.name, "Update form")
        self.assertEqual(form.slug, "update-form")
        self.assertFalse(form.active)

    def test_unsupported_patch(self):
        form = FormFactory.create(
            generate_minimal_setup=True,
            name="Create form",
            slug="create-form",
        )

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": str(form.uuid)},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [],
        }
        response = self.client.patch(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(Form.objects.count(), 1)

    def test_unsupported_post(self):
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "steps": [],
        }
        response = self.client.post(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(Form.objects.count(), 0)

    @patch("openforms.forms.api.v3.serializers.form.run_formio_config_diagnostics")
    def test_can_save_form_definitions_that_do_not_pass_strict_msgspec_validation(
        self, mock_run_formio_config_diagnostics: MagicMock
    ):
        # we (plan to) run strict validation in the background to prepare for the switch
        # in code to stricter definitions, but that should run in diagnostic mode and
        # not break existing forms
        url = reverse("api:v3:form-detail", kwargs={"uuid": uuid4()})
        data = {
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": uuid4(),
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": None,  # must be bool in msgspec!
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "Form configuratie 1"}},
                    },
                },
            ],
            "translations": {"nl": {"name": "Create form"}},
        }

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        form_definition = FormDefinition.objects.get()
        mock_run_formio_config_diagnostics.assert_called_once_with(
            form_definition_id=form_definition.pk
        )


class FormEndpointVariableTests(APITestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()

        cls.admin_user = UserFactory.create(
            is_staff=True, user_permissions=("forms.change_form",)
        )

    def setUp(self) -> None:
        super().setUp()

        self.client.force_authenticate(user=self.admin_user)

    @tag("gh-5142")
    def test_user_defined_variables(self):
        form_definition_uuid = uuid4()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "variables": [
                {
                    "name": "extra_var",
                    "key": "extra_var",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.string,
                },
            ],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Form.objects.count(), 1)
        form = Form.objects.get()
        variables = form.formvariable_set.order_by("name")

        # component variable, generated for the form step (based on the form defintion)
        self.assertEqual(variables[0].name, "component1")
        self.assertEqual(variables[0].key, "component1")
        self.assertEqual(variables[0].source, FormVariableSources.component)
        self.assertEqual(variables[0].form_definition.uuid, form_definition_uuid)
        self.assertEqual(variables[0].data_type, FormVariableDataTypes.string)

        # user defined variable, from the request body
        self.assertEqual(variables[1].name, "extra_var")
        self.assertEqual(variables[1].key, "extra_var")
        self.assertEqual(variables[1].source, FormVariableSources.user_defined)
        self.assertIsNone(variables[1].form_definition)
        self.assertEqual(variables[1].data_type, FormVariableDataTypes.string)

        # This bug was introduced with the fix for GH-5058 (commit d86a1bbd), where
        # FormVariableListSerializer no longer processes component variables. This means
        # that after saving the serializer, `serializer.data` only contains user-defined
        # variables, and we have to ensure it returns all form variables with another
        # serializer.
        with self.subTest("variables list endpoint returns all variables"):
            variables_endpoint = reverse(
                "api:form-variables", kwargs={"uuid_or_slug": form.uuid}
            )

            response = self.client.get(variables_endpoint)

            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(len(response.data), 2)  # component variable + user defined

    def test_initial_value_case_is_kept(self):
        url = reverse("api:v3:form-detail", kwargs={"uuid": uuid4()})
        data = {
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": uuid4(),
                        "configuration": {"components": []},
                        "translations": {"nl": {"name": "Form definition 1"}},
                    },
                },
            ],
            "translations": {"nl": {"name": "Test form"}},
            "variables": [
                {
                    "key": "someKey",
                    "name": "Test",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.object,
                    "initialValue": {
                        "VALUE IN UPPERCASE": True,
                        "VALUE-IN-UPPER-KEBAB-CASE": True,
                        "VALUE_IN_UPPER_SNAKE_CASE": False,
                        "value in lower case": False,
                        "value-in-lower-kebab-case": False,
                        "value_in_lower_snake_case": True,
                    },
                },
            ],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        variable = FormVariable.objects.get()
        self.assertEqual(
            variable.initial_value,
            {
                "VALUE IN UPPERCASE": True,
                "VALUE-IN-UPPER-KEBAB-CASE": True,
                "VALUE_IN_UPPER_SNAKE_CASE": False,
                "value in lower case": False,
                "value-in-lower-kebab-case": False,
                "value_in_lower_snake_case": True,
            },
        )

    def test_it_validates_the_variable_key_format(self):
        url = reverse("api:v3:form-detail", kwargs={"uuid": uuid4()})
        data = {
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": uuid4(),
                        "configuration": {"components": []},
                        "translations": {"nl": {"name": "Form definition 1"}},
                    },
                },
            ],
            "translations": {"nl": {"name": "Test form"}},
            "variables": [
                {
                    "key": "test-with_dots.valid",
                    "name": "Test 1",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.string,
                    "initialValue": "",
                },
                {
                    "key": "test-with_dots.invalid.",
                    "name": "Test 2",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.string,
                    "initialValue": "",
                },
                {
                    "key": "normal_key",
                    "name": "",  # missing name
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.string,
                    "initialValue": "",
                },
            ],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        errors = response.json()["invalidParams"]
        self.assertEqual(len(errors), 2)
        error_1, error_2 = errors

        self.assertEqual(error_1["name"], "variables.1.key")
        self.assertEqual(error_1["code"], "invalid")

        self.assertEqual(error_2["name"], "variables.2.name")
        self.assertEqual(error_2["code"], "blank")

    def test_user_defined_profile_form_variable(self):
        customer_interactions_api = CustomerInteractionsAPIGroupConfigFactory.create()
        form_definition_uuid = uuid4()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "customerProfile",
                                    "key": "profile",
                                    "label": "Profile",
                                    "digitalAddressTypes": ["email"],
                                    "shouldUpdateCustomerData": True,
                                }
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "variables": [
                {
                    "name": "profile-prefill",
                    "key": "profilePrefill",
                    "source": FormVariableSources.user_defined,
                    "prefillPlugin": COMMUNICATION_PREFERENCES_PLUGIN_IDENTIFIER,
                    "prefillAttribute": "",
                    "prefillIdentifierRole": "main",
                    "prefillOptions": {
                        "customerInteractionsApiGroup": customer_interactions_api.identifier,
                        "profileFormVariable": "profile",
                    },
                    "dataType": FormVariableDataTypes.string,
                },
            ],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Form.objects.count(), 1)
        form = Form.objects.get()
        variables = form.formvariable_set.order_by("name")

        # component variable, generated for the form step (based on the form defintion)
        self.assertEqual(variables[0].name, "Profile")
        self.assertEqual(variables[0].key, "profile")
        self.assertEqual(variables[0].source, FormVariableSources.component)
        self.assertEqual(variables[0].form_definition.uuid, form_definition_uuid)
        self.assertEqual(variables[0].data_type, FormVariableDataTypes.array)

        # user defined variable, from the request body
        self.assertEqual(variables[1].name, "profile-prefill")
        self.assertEqual(variables[1].key, "profilePrefill")
        self.assertEqual(variables[1].source, FormVariableSources.user_defined)
        self.assertIsNone(variables[1].form_definition)
        self.assertEqual(variables[1].data_type, FormVariableDataTypes.string)

    def test_it_accepts_inline_service_fetch_configs(self):
        form_definition_uuid = uuid4()
        service = ServiceFactory.create()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )

        with self.subTest("Create form"):
            data = {
                "name": "Create form",
                "slug": "create-form",
                "steps": [
                    {
                        "slug": "step-1",
                        "formDefinition": {
                            "uuid": form_definition_uuid,
                            "configuration": {
                                "components": [
                                    {
                                        "type": "textfield",
                                        "key": "component1",
                                        "label": "component1",
                                        "hidden": False,
                                        "clearOnHide": True,
                                    },
                                ],
                            },
                            "translations": {
                                "en": {
                                    "name": "Form configuration 1",
                                    "internalName": "Form configuration 1",
                                },
                                "nl": {
                                    "name": "Form configuratie 1",
                                    "internalName": "Form configuratie 1",
                                },
                            },
                        },
                    },
                ],
                "variables": [
                    {
                        "name": "extra_var",
                        "key": "extra_var",
                        "source": FormVariableSources.user_defined,
                        "dataType": FormVariableDataTypes.string,
                        "serviceFetchConfiguration": {
                            "name": "Service fetch configuration 1",
                            "service": service.uuid,
                            "path": "/foobar",
                            "method": ServiceFetchMethods.get,
                            "headers": {
                                "Foo": "Bar",
                                "header1": "value1",
                            },
                            "queryParams": {
                                "Bar": ["Foo"],
                            },
                            "body": None,
                            "dataMappingType": DataMappingTypes.jq,
                            "mappingExpression": '{"X-It": "someThing"}',
                            "cacheTimeout": None,
                        },
                    },
                ],
                "logicRules": [
                    {
                        "order": 0,
                        "jsonLogicTrigger": True,
                        "is_advanced": True,
                        "actions": [
                            {
                                "action": {
                                    "type": "fetch-from-service",
                                    "value": "",
                                },
                                "variable": "extra_var",
                            },
                        ],
                    },
                ],
            }
            response = self.client.put(url, data=data)

            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            self.assertEqual(Form.objects.count(), 1)
            form = Form.objects.get()
            variables = form.formvariable_set.order_by("source", "name")
            assert len(variables) == 2

            service_fetch_configuration = variables[1].service_fetch_configuration
            assert service_fetch_configuration
            self.assertEqual(
                service_fetch_configuration.name, "Service fetch configuration 1"
            )
            self.assertEqual(service_fetch_configuration.service, service)
            self.assertEqual(service_fetch_configuration.path, "/foobar")
            self.assertEqual(
                service_fetch_configuration.method, ServiceFetchMethods.get
            )
            self.assertEqual(
                service_fetch_configuration.headers, {"Foo": "Bar", "header1": "value1"}
            )
            self.assertEqual(service_fetch_configuration.query_params, {"Bar": ["Foo"]})
            self.assertIsNone(service_fetch_configuration.body)
            self.assertEqual(
                service_fetch_configuration.data_mapping_type, DataMappingTypes.jq
            )
            self.assertEqual(
                service_fetch_configuration.mapping_expression, '{"X-It": "someThing"}'
            )
            self.assertIsNone(service_fetch_configuration.cache_timeout)

        with self.subTest("Update form"):
            data = {
                "name": "Update form",
                "slug": "update-form",
                "steps": [
                    {
                        "slug": "step-1",
                        "formDefinition": {
                            "uuid": form_definition_uuid,
                            "configuration": {
                                "components": [
                                    {
                                        "type": "textfield",
                                        "key": "component1",
                                        "label": "component1",
                                        "hidden": False,
                                        "clearOnHide": True,
                                    },
                                ],
                            },
                            "translations": {
                                "en": {
                                    "name": "Form configuration 1",
                                    "internalName": "Form configuration 1",
                                },
                                "nl": {
                                    "name": "Form configuratie 1",
                                    "internalName": "Form configuratie 1",
                                },
                            },
                        },
                    },
                ],
                "variables": [
                    {
                        "name": "extra_var",
                        "key": "extra_var",
                        "source": FormVariableSources.user_defined,
                        "dataType": FormVariableDataTypes.string,
                        "serviceFetchConfiguration": {
                            "name": "Service fetch configuration 1",
                            "service": service.uuid,
                            "path": "/foobar",
                            "method": ServiceFetchMethods.get,
                            "headers": {
                                "Foo": "Bar",
                                "header1": "value1",
                            },
                            "queryParams": {
                                "Bar": ["Foo"],
                            },
                            "body": None,
                            "dataMappingType": "",
                            "mappingExpression": None,
                            "cacheTimeout": None,
                        },
                    },
                ],
                "logicRules": [
                    {
                        "order": 0,
                        "jsonLogicTrigger": True,
                        "is_advanced": True,
                        "actions": [
                            {
                                "action": {
                                    "type": "fetch-from-service",
                                    "value": "",
                                },
                                "variable": "extra_var",
                            },
                        ],
                    },
                ],
            }
            response = self.client.put(url, data=data)

            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(Form.objects.count(), 1)
            form = Form.objects.get()
            variables = form.formvariable_set.order_by("source", "name")
            assert len(variables) == 2

            service_fetch_configuration = variables[1].service_fetch_configuration
            assert service_fetch_configuration
            self.assertEqual(
                service_fetch_configuration.name, "Service fetch configuration 1"
            )
            self.assertEqual(service_fetch_configuration.service, service)
            self.assertEqual(service_fetch_configuration.path, "/foobar")
            self.assertEqual(
                service_fetch_configuration.method, ServiceFetchMethods.get
            )
            self.assertEqual(
                service_fetch_configuration.headers, {"Foo": "Bar", "header1": "value1"}
            )
            self.assertEqual(service_fetch_configuration.query_params, {"Bar": ["Foo"]})
            self.assertIsNone(service_fetch_configuration.body)
            self.assertEqual(service_fetch_configuration.data_mapping_type, "")
            self.assertIsNone(service_fetch_configuration.mapping_expression)
            self.assertIsNone(service_fetch_configuration.cache_timeout)

    def test_reuse_service_fetch_configuration(self):
        service = ServiceFactory.create()
        initial_service_fetch_configuration = ServiceFetchConfigurationFactory.create(
            name="Service fetch configuration foo", service=service
        )
        form_definition_uuid = uuid4()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )

        with self.subTest("Create form"):
            data = {
                "translations": {
                    "nl": {"name": "Create form"},
                    "en": {"name": "Create form"},
                },
                "slug": "create-form",
                "steps": [
                    {
                        "slug": "step-1",
                        "formDefinition": {
                            "uuid": form_definition_uuid,
                            "configuration": {
                                "components": [
                                    {
                                        "type": "textfield",
                                        "key": "component1",
                                        "label": "component1",
                                        "hidden": False,
                                        "clearOnHide": True,
                                    },
                                ],
                            },
                            "translations": {
                                "en": {
                                    "name": "Form configuration 1",
                                    "internalName": "Form configuration 1",
                                },
                                "nl": {
                                    "name": "Form configuratie 1",
                                    "internalName": "Form configuratie 1",
                                },
                            },
                        },
                    },
                ],
                "variables": [
                    {
                        "name": "extra_var",
                        "key": "extra_var",
                        "source": FormVariableSources.user_defined,
                        "dataType": FormVariableDataTypes.string,
                        "serviceFetchConfiguration": {
                            "id": initial_service_fetch_configuration.pk,
                            "name": "Service fetch configuration 1",
                            "service": service.uuid,
                            "path": "/foobar",
                            "method": ServiceFetchMethods.get,
                            "headers": {
                                "Foo": "Bar",
                            },
                            "queryParams": {
                                "Bar": ["Foo"],
                            },
                            "body": None,
                            "dataMappingType": "",
                            "mappingExpression": None,
                            "cacheTimeout": None,
                        },
                    },
                ],
            }
            response = self.client.put(url, data=data)

            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            self.assertEqual(Form.objects.count(), 1)
            form = Form.objects.get()
            variables = form.formvariable_set.order_by("source", "name")
            assert len(variables) == 2

            service_fetch_configuration = variables[1].service_fetch_configuration
            assert service_fetch_configuration
            self.assertEqual(
                initial_service_fetch_configuration, service_fetch_configuration
            )
            self.assertEqual(
                service_fetch_configuration.name, "Service fetch configuration 1"
            )

        with self.subTest("Update form"):
            data = {
                "translations": {
                    "nl": {"name": "Update form"},
                    "en": {"name": "Update form"},
                },
                "slug": "update-form",
                "steps": [
                    {
                        "slug": "step-1",
                        "formDefinition": {
                            "uuid": form_definition_uuid,
                            "configuration": {
                                "components": [
                                    {
                                        "type": "textfield",
                                        "key": "component1",
                                        "label": "component1",
                                        "hidden": False,
                                        "clearOnHide": True,
                                    },
                                ],
                            },
                            "translations": {
                                "en": {
                                    "name": "Form configuration 1",
                                    "internalName": "Form configuration 1",
                                },
                                "nl": {
                                    "name": "Form configuratie 1",
                                    "internalName": "Form configuratie 1",
                                },
                            },
                        },
                    },
                ],
                "variables": [
                    {
                        "name": "extra_var",
                        "key": "extra_var",
                        "source": FormVariableSources.user_defined,
                        "dataType": FormVariableDataTypes.string,
                        "serviceFetchConfiguration": {
                            "id": initial_service_fetch_configuration.pk,
                            "name": "Service fetch configuration 2",
                            "service": service.uuid,
                            "path": "/foobar",
                            "method": ServiceFetchMethods.get,
                            "headers": {
                                "Foo": "Bar",
                            },
                            "queryParams": {
                                "Bar": ["Foo"],
                            },
                            "body": None,
                            "dataMappingType": "",
                            "mappingExpression": None,
                            "cacheTimeout": None,
                        },
                    },
                ],
            }
            response = self.client.put(url, data=data)

            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(Form.objects.count(), 1)
            form = Form.objects.get()
            variables = form.formvariable_set.order_by("source", "name")
            assert len(variables) == 2

            service_fetch_configuration = variables[1].service_fetch_configuration
            assert service_fetch_configuration
            self.assertEqual(
                initial_service_fetch_configuration, service_fetch_configuration
            )
            self.assertEqual(
                service_fetch_configuration.name, "Service fetch configuration 2"
            )

    @override_settings(LANGUAGE_CODE="en")
    def test_inline_service_fetch_configs_can_return_errors(self):
        service = ServiceFactory.create()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {"nl": {"name": "Create form"}},
            "slug": "create-form",
            "steps": [],
            "variables": [
                {
                    "form_definition": None,
                    "name": "faulty_x",
                    "key": "x",
                    "source": FormVariableSources.user_defined,
                    "data_type": FormVariableDataTypes.string,
                    "initialValue": None,
                    "service_fetch_configuration": {
                        "name": "GET foo",
                        "service": service.uuid,
                        "path": "irrelevant/path",
                        "method": ServiceFetchMethods.get,
                        "data_mapping_type": DataMappingTypes.json_logic,
                        "mapping_expression": {"bork": []},
                    },
                },
                {
                    "form_definition": None,
                    "name": "faulty_y",
                    "key": "y",
                    "source": FormVariableSources.user_defined,
                    "data_type": FormVariableDataTypes.string,
                    "initialValue": None,
                    "service_fetch_configuration": {
                        "id": None,
                        "name": "GET foo",
                        "service": service.uuid,
                        "path": "irrelevant/path",
                        "method": ServiceFetchMethods.get,
                        "data_mapping_type": DataMappingTypes.json_logic,
                        "mapping_expression": {"borkbork": []},
                    },
                },
                {
                    "form_definition": None,
                    "name": "faulty_z",
                    "key": "z",
                    "source": FormVariableSources.user_defined,
                    "data_type": FormVariableDataTypes.string,
                    "initialValue": None,
                    "service_fetch_configuration": {
                        "id": -1,  # does not exist
                        "name": "GET foo",
                        "service": service.uuid,
                        "path": "irrelevant/path",
                        "method": ServiceFetchMethods.get,
                        "data_mapping_type": DataMappingTypes.json_logic,
                        "mapping_expression": {"var": "x"},
                    },
                },
            ],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        errors = response.json()["invalidParams"]
        self.assertEqual(len(errors), 3)
        error_0, error_1, error_2 = errors

        self.assertEqual(
            error_0["name"], "variables.0.serviceFetchConfiguration.mappingExpression"
        )
        self.assertEqual(error_0["code"], "json_logic_invalid")
        self.assertEqual(
            error_0["reason"],
            "The expression could not be compiled (Unrecognized operation bork).",
        )

        self.assertEqual(
            error_1["name"], "variables.1.serviceFetchConfiguration.mappingExpression"
        )
        self.assertEqual(error_1["code"], "json_logic_invalid")
        self.assertEqual(
            error_1["reason"],
            "The expression could not be compiled (Unrecognized operation borkbork).",
        )

        self.assertEqual(
            error_2["reason"],
            "The service fetch configuration with identifier -1 does not exist",
        )
        self.assertEqual(error_2["name"], "variables.2.serviceFetchConfiguration.id")
        self.assertEqual(error_2["code"], "not_found")

    def test_cannot_create_service_configuration_with_disallowed_headers(self):
        form_definition_uuid = uuid4()
        service = ServiceFactory.create()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )

        data = {
            "name": "Create form",
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "configuration": {
                            "components": [],
                        },
                        "translations": {
                            "nl": {
                                "name": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "variables": [
                {
                    "name": "extra_var",
                    "key": "extra_var",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.string,
                    "serviceFetchConfiguration": {
                        "name": "Service fetch configuration 1",
                        "service": service.uuid,
                        "path": "/foobar",
                        "method": ServiceFetchMethods.get,
                        "headers": {
                            "Authorization": "Secret",
                        },
                        "body": None,
                        "dataMappingType": "",
                        "mappingExpression": None,
                        "cacheTimeout": None,
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": True,
                    "is_advanced": True,
                    "actions": [
                        {
                            "action": {
                                "type": "fetch-from-service",
                                "value": "",
                            },
                            "variable": "extra_var",
                        },
                    ],
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Form.objects.count(), 0)
        error = response_data["invalidParams"][0]
        self.assertEqual(
            error["reason"],
            _(
                "The following authentication credentials were detected in the headers: {headers}. "
                "Authentication credentials must be configured on the service."
            ).format(headers="authorization"),
        )

    def test_update_recreates_variables(self):
        form = FormFactory.create()
        form_step_1_definition_uuid = UUID("7284fcde-0cde-4cb4-b2e5-1e472fceccfb")
        FormStepFactory.create(
            form=form,
            form_definition__uuid=form_step_1_definition_uuid,
            form_definition__configuration={
                "components": [
                    {
                        "type": "textfield",
                        "key": "name",
                        "label": "name",
                    },
                    {
                        "type": "number",
                        "key": "age",
                        "label": "age",
                    },
                ]
            },
        )
        form_step_2_definition_uuid = UUID("3ab6da26-7407-4a39-a77c-8fd846ab6d8d")
        FormStepFactory.create(
            form=form,
            form_definition__uuid=form_step_2_definition_uuid,
            form_definition__configuration={
                "components": [
                    {
                        "type": "number",
                        "key": "nLargeBoxes",
                        "label": "nLargeBoxes",
                    },
                    {
                        "type": "number",
                        "key": "nGiganticBoxes",
                        "label": "nGiganticBoxes",
                    },
                ]
            },
        )

        form_step_3_definition_uuid = UUID("0d4a67fb-1aa3-4568-a5b3-a374842c048d")

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_step_1_definition_uuid,
                        "isReusable": False,
                        "loginRequired": False,
                        "configuration": {
                            "components": [
                                {
                                    "type": "number",
                                    "key": "age",
                                    "label": "age",
                                },
                                {
                                    "type": "textfield",
                                    "key": "email",
                                    "label": "email",
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
                {
                    "slug": "step-2",
                    "formDefinition": {
                        "uuid": form_step_2_definition_uuid,
                        "isReusable": False,
                        "loginRequired": True,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "city",
                                    "label": "city",
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 2",
                                "internalName": "Form configuration 2",
                            },
                            "nl": {
                                "name": "Form configuratie 2",
                                "internalName": "Form configuratie 2",
                            },
                        },
                    },
                },
                {
                    "slug": "step-3",
                    "formDefinition": {
                        "uuid": form_step_3_definition_uuid,
                        "isReusable": False,
                        "loginRequired": True,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "streetname",
                                    "label": "streetname",
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 3",
                                "internalName": "Form configuration 3",
                            },
                            "nl": {
                                "name": "Form configuratie 3",
                                "internalName": "Form configuratie 3",
                            },
                        },
                    },
                },
            ],
            "variables": [
                {
                    "name": "extra_var",
                    "key": "extra_var",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.string,
                },
            ],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(Form.objects.count(), 1)
        form = Form.objects.get()
        variables = form.formvariable_set.order_by("source", "name")

        self.assertEqual(variables.count(), 5)

        # component variables, generated for the form step (based on the form defintion)
        self.assertEqual(variables[0].name, "age")
        self.assertEqual(variables[0].key, "age")
        self.assertEqual(variables[0].source, FormVariableSources.component)
        self.assertEqual(variables[0].form_definition.uuid, form_step_1_definition_uuid)
        self.assertEqual(variables[0].data_type, FormVariableDataTypes.float)
        self.assertEqual(variables[1].name, "city")
        self.assertEqual(variables[1].key, "city")
        self.assertEqual(variables[1].source, FormVariableSources.component)
        self.assertEqual(variables[1].form_definition.uuid, form_step_2_definition_uuid)
        self.assertEqual(variables[1].data_type, FormVariableDataTypes.string)
        self.assertEqual(variables[2].name, "email")
        self.assertEqual(variables[2].key, "email")
        self.assertEqual(variables[2].source, FormVariableSources.component)
        self.assertEqual(variables[2].form_definition.uuid, form_step_1_definition_uuid)
        self.assertEqual(variables[2].data_type, FormVariableDataTypes.string)
        self.assertEqual(variables[3].name, "streetname")
        self.assertEqual(variables[3].key, "streetname")
        self.assertEqual(variables[3].source, FormVariableSources.component)
        self.assertEqual(variables[3].form_definition.uuid, form_step_3_definition_uuid)
        self.assertEqual(variables[3].data_type, FormVariableDataTypes.string)

        # user defined variable, from the request body
        self.assertEqual(variables[4].name, "extra_var")
        self.assertEqual(variables[4].key, "extra_var")
        self.assertEqual(variables[4].source, FormVariableSources.user_defined)
        self.assertIsNone(variables[4].form_definition)
        self.assertEqual(variables[4].data_type, FormVariableDataTypes.string)

    def test_component_variables_ignored(self):
        form_definition_uuid = uuid4()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )

        with self.subTest("Create form"):
            data = {
                "translations": {
                    "nl": {"name": "Create form"},
                    "en": {"name": "Create form"},
                },
                "slug": "create-form",
                "steps": [
                    {
                        "slug": "step-1",
                        "formDefinition": {
                            "uuid": form_definition_uuid,
                            "configuration": {
                                "components": [
                                    {
                                        "type": "textfield",
                                        "key": "component1",
                                        "label": "component1",
                                        "hidden": False,
                                        "clearOnHide": True,
                                    },
                                ],
                            },
                            "translations": {
                                "en": {
                                    "name": "Form configuration 1",
                                    "internalName": "Form configuration 1",
                                },
                                "nl": {
                                    "name": "Form configuratie 1",
                                    "internalName": "Form configuratie 1",
                                },
                            },
                        },
                    },
                ],
                "variables": [
                    {
                        "name": "extra_var",
                        "key": "extra_var",
                        "source": FormVariableSources.user_defined,
                        "dataType": FormVariableDataTypes.string,
                    },
                    {
                        "name": "ignored",
                        "key": "textfield",
                        "source": FormVariableSources.component,
                        "dataType": FormVariableDataTypes.string,
                    },
                ],
            }
            response = self.client.put(url, data=data)

            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            self.assertEqual(Form.objects.count(), 1)
            form = Form.objects.get()
            variables = form.formvariable_set.order_by("name")
            self.assertEqual(variables.count(), 2)

            # component variable, generated for the form step (based on the form defintion)
            self.assertEqual(variables[0].name, "component1")
            self.assertEqual(variables[0].key, "component1")

            # user defined variable, from the request body
            self.assertEqual(variables[1].key, "extra_var")
            self.assertEqual(variables[1].source, FormVariableSources.user_defined)

        with self.subTest("Update form"):
            data = {
                "translations": {
                    "nl": {"name": "Create form"},
                    "en": {"name": "Create form"},
                },
                "slug": "create-form",
                "steps": [
                    {
                        "slug": "step-1",
                        "formDefinition": {
                            "uuid": form_definition_uuid,
                            "configuration": {
                                "components": [
                                    {
                                        "type": "textfield",
                                        "key": "component1",
                                        "label": "component1",
                                        "hidden": False,
                                        "clearOnHide": True,
                                    },
                                ],
                            },
                            "translations": {
                                "en": {
                                    "name": "Form configuration 1",
                                    "internalName": "Form configuration 1",
                                },
                                "nl": {
                                    "name": "Form configuratie 1",
                                    "internalName": "Form configuratie 1",
                                },
                            },
                        },
                    },
                ],
                "variables": [
                    {
                        "name": "extra_var",
                        "key": "extra_var",
                        "source": FormVariableSources.user_defined,
                        "dataType": FormVariableDataTypes.string,
                    },
                    {
                        "name": "ignored",
                        "key": "textfield",
                        "source": FormVariableSources.component,
                        "dataType": FormVariableDataTypes.string,
                    },
                ],
            }
            response = self.client.put(url, data=data)

            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(Form.objects.count(), 1)
            form = Form.objects.get()
            variables = form.formvariable_set.order_by("name")
            self.assertEqual(variables.count(), 2)

            # component variable, generated for the form step (based on the form defintion)
            self.assertEqual(variables[0].name, "component1")
            self.assertEqual(variables[0].key, "component1")

            # user defined variable, from the request body
            self.assertEqual(variables[1].key, "extra_var")
            self.assertEqual(variables[1].source, FormVariableSources.user_defined)

    def test_variable_keys_must_be_unique_within_a_form(self):
        url = reverse("api:v3:form-detail", kwargs={"uuid": uuid4()})
        data = {
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": uuid4(),
                        "configuration": {"components": []},
                        "translations": {"nl": {"name": "Form definition 1"}},
                    },
                },
            ],
            "translations": {"nl": {"name": "Test form"}},
            "variables": [
                {
                    "key": "test-not-unique",
                    "name": "Test 1",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.string,
                    "initialValue": "",
                },
                {
                    "key": "test-not-unique",
                    "name": "Test 2",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.string,
                    "initialValue": "",
                },
            ],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        error = response.json()["invalidParams"][0]
        self.assertEqual(error["name"], "variables")
        self.assertEqual(error["code"], "unique")

    def test_static_variable_collision(self):
        form_definition_uuid = uuid4()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "variables": [
                {
                    "name": "extra_var",
                    "key": "extra_var",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.string,
                },
                {
                    "name": "Static variable collision",
                    "key": "form_name",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.string,
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Form.objects.count(), 0)
        self.assertEqual(len(response_data["invalidParams"]), 1)
        error_message = response_data["invalidParams"][0]
        self.assertEqual(error_message["code"], "unique")
        self.assertEqual(error_message["name"], "variables.1")
        self.assertTrue("static variable keys" in error_message["reason"])

    def test_component_variable_collision(self):
        form_definition_uuid = uuid4()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "variables": [
                {
                    "name": "extra_var",
                    "key": "extra_var",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.string,
                },
                {
                    "name": "Component variable collision",
                    "key": "component1",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.string,
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Form.objects.count(), 0)
        self.assertEqual(len(response_data["invalidParams"]), 1)
        error_message = response_data["invalidParams"][0]
        self.assertEqual(error_message["code"], "unique")
        self.assertEqual(error_message["name"], "variables.1")
        self.assertTrue("component variable keys" in error_message["reason"])

    def test_it_validates_prefill_configuration_constraints(self):
        # set up a test-only prefill registry to validate against to ensure we're
        # testing the generic pattern
        register = get_test_prefill_registry()

        @register("demo-options")
        class OptionsPrefill(DemoPrefill):
            pass

        cm = patch_prefill_registry(register)
        cm.__enter__()
        self.addCleanup(lambda: cm.__exit__(None, None, None))

        url = reverse("api:v3:form-detail", kwargs={"uuid": uuid4()})
        fd_uuid = uuid4()
        base_data = {
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": fd_uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "Text",
                                }
                            ]
                        },
                        "translations": {"nl": {"name": "Form definition 1"}},
                    },
                },
            ],
            "translations": {"nl": {"name": "Test form"}},
            "variables": [],
        }

        # the v2 endpoint would actively validate this doesn't happen, but the v3
        # endpoint just discards the component variables anyway
        with self.subTest("passing prefill options to component variables is ignored"):
            data = {
                **base_data,
                "variables": [
                    {
                        "name": "Text",
                        "key": "component1",
                        "source": FormVariableSources.component,
                        "dataType": FormVariableDataTypes.string,
                        "prefillPlugin": "demo-options",
                        "prefillAttribute": "test",
                        "prefillOptions": {"foo": "bar"},
                    },
                ],
            }

            response = self.client.put(url, data=data)

            self.assertIn(
                response.status_code,
                (
                    status.HTTP_200_OK,
                    status.HTTP_201_CREATED,
                    status.HTTP_400_BAD_REQUEST,
                ),
            )
            form = Form.objects.get()
            variable = form.formvariable_set.get(key="component1")
            # not taken from endpoint call
            self.assertEqual(variable.prefill_plugin, "")
            self.assertEqual(variable.prefill_attribute, "")
            self.assertEqual(variable.prefill_options, {})

        with self.subTest("prevent attribute and options to be specified together"):
            data = {
                **base_data,
                "variables": [
                    {
                        "name": "Custom",
                        "key": "custom",
                        "source": FormVariableSources.user_defined,
                        "dataType": FormVariableDataTypes.string,
                        "prefillPlugin": "demo-options",
                        "prefillAttribute": "test",
                        "prefillOptions": {"foo": "bar"},
                    },
                ],
            }

            response = self.client.put(url, data=data)

            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            error = response.json()["invalidParams"][0]
            self.assertEqual(error["name"], "variables.0")
            self.assertEqual(error["code"], "invalid")
            self.assertEqual(
                error["reason"],
                _(
                    "Prefill plugin, attribute and options can not be specified at the same time."
                ),
            )

        with self.subTest("require attribute or options to be specified"):
            data = {
                **base_data,
                "variables": [
                    {
                        "name": "Custom",
                        "key": "custom",
                        "source": FormVariableSources.user_defined,
                        "dataType": FormVariableDataTypes.string,
                        "prefillPlugin": "demo-options",
                    },
                ],
            }

            response = self.client.put(url, data=data)

            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            error = response.json()["invalidParams"][0]
            self.assertEqual(error["name"], "variables.0")
            self.assertEqual(error["code"], "invalid")
            self.assertEqual(
                error["reason"],
                _(
                    "Prefill plugin must be specified with either prefill attribute or prefill options."
                ),
            )

        with self.subTest("missing required prefillPlugin field"):
            data = {
                **base_data,
                "variables": [
                    {
                        "name": "Custom",
                        "key": "custom",
                        "source": FormVariableSources.user_defined,
                        "dataType": FormVariableDataTypes.string,
                        "prefillAttribute": "test",
                        "prefillOptions": {"foo": "bar"},
                    },
                ],
            }

            response = self.client.put(url, data=data)

            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            error = response.json()["invalidParams"][0]
            self.assertEqual(error["name"], "variables.0")
            self.assertEqual(error["code"], "invalid")
            self.assertEqual(
                error["reason"],
                _(
                    "Prefill plugin must be specified with either prefill attribute or prefill options."
                ),
            )

        with self.subTest("plugin otions shape is validated"):
            data = {
                **base_data,
                "variables": [
                    {
                        "name": "Custom",
                        "key": "custom",
                        "source": FormVariableSources.user_defined,
                        "dataType": FormVariableDataTypes.string,
                        "prefillPlugin": "demo-options",
                        "prefillOptions": {"foo": None},
                    },
                ],
            }

            response = self.client.put(url, data=data)

            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            error = response.json()["invalidParams"][0]
            self.assertEqual(error["name"], "variables.0.prefillOptions.foo")
            self.assertEqual(error["code"], "null")

    def test_user_defined_profile_form_variable_incorrect_component_type(self):
        customer_interactions_api = CustomerInteractionsAPIGroupConfigFactory.create()
        form_definition_uuid = uuid4()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "customerProfile",
                                    "key": "profile",
                                    "label": "Profile",
                                    "digitalAddressTypes": ["email"],
                                    "shouldUpdateCustomerData": True,
                                },
                                {
                                    "type": "textfield",
                                    "key": "textfield",
                                    "label": "Text field",
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "variables": [
                {
                    "name": "profile-prefill",
                    "key": "profilePrefill",
                    "source": FormVariableSources.user_defined,
                    "prefillPlugin": COMMUNICATION_PREFERENCES_PLUGIN_IDENTIFIER,
                    "prefillAttribute": "",
                    "prefillIdentifierRole": "main",
                    "prefillOptions": {
                        "customerInteractionsApiGroup": customer_interactions_api.identifier,
                        "profileFormVariable": "textfield",
                    },
                    "dataType": FormVariableDataTypes.string,
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Form.objects.count(), 0)
        self.assertEqual(len(response_data["invalidParams"]), 1)
        error_message = response_data["invalidParams"][0]
        self.assertEqual(error_message["code"], "invalid")
        self.assertEqual(error_message["name"], "variables.0")
        self.assertEqual(
            error_message["reason"],
            _(
                "Only variables of 'profile' components are allowed as "
                "profile form variable."
            ),
        )

    @tag("gh-5872")
    def test_multiple_profile_variables_same_component(self):
        customer_interactions_api = CustomerInteractionsAPIGroupConfigFactory.create()
        form_definition_uuid = uuid4()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "isReusable": False,
                        "loginRequired": False,
                        "configuration": {
                            "components": [
                                {
                                    "type": "customerProfile",
                                    "key": "profile",
                                    "label": "Profile",
                                    "digitalAddressTypes": ["email"],
                                    "shouldUpdateCustomerData": True,
                                }
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "variables": [
                {
                    "name": "profile-prefill",
                    "key": "profilePrefill",
                    "source": FormVariableSources.user_defined,
                    "prefillPlugin": COMMUNICATION_PREFERENCES_PLUGIN_IDENTIFIER,
                    "prefillAttribute": "",
                    "prefillIdentifierRole": "main",
                    "prefillOptions": {
                        "customerInteractionsApiGroup": customer_interactions_api.identifier,
                        "profileFormVariable": "profile",
                    },
                    "dataType": FormVariableDataTypes.string,
                },
                {
                    "name": "profile-prefill",
                    "key": "profilePrefill2",
                    "source": FormVariableSources.user_defined,
                    "prefillPlugin": COMMUNICATION_PREFERENCES_PLUGIN_IDENTIFIER,
                    "prefillAttribute": "",
                    "prefillIdentifierRole": "main",
                    "prefillOptions": {
                        "customerInteractionsApiGroup": customer_interactions_api.identifier,
                        "profileFormVariable": "profile",
                    },
                    "dataType": FormVariableDataTypes.string,
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Form.objects.count(), 0)
        self.assertEqual(len(response_data["invalidParams"]), 1)
        error_message = response_data["invalidParams"][0]
        self.assertEqual(error_message["code"], "unique")
        self.assertEqual(error_message["name"], "variables.1")
        self.assertEqual(
            error_message["reason"],
            _(
                "This profile form variable is already used in another "
                "communication preferences prefill plugin."
            ),
        )

    @tag("gh-5872")
    def test_profile_form_variable_unknown_key(self):
        customer_interactions_api = CustomerInteractionsAPIGroupConfigFactory.create()
        form_definition_uuid = uuid4()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "customerProfile",
                                    "key": "profile",
                                    "label": "Profile",
                                    "digitalAddressTypes": ["email"],
                                    "shouldUpdateCustomerData": True,
                                }
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "variables": [
                {
                    "name": "profile-prefill",
                    "key": "profilePrefill",
                    "source": FormVariableSources.user_defined,
                    "prefillPlugin": COMMUNICATION_PREFERENCES_PLUGIN_IDENTIFIER,
                    "prefillAttribute": "",
                    "prefillIdentifierRole": "main",
                    "prefillOptions": {
                        "customerInteractionsApiGroup": customer_interactions_api.identifier,
                        "profileFormVariable": "foobar",
                    },
                    "dataType": FormVariableDataTypes.string,
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Form.objects.count(), 0)
        self.assertEqual(len(response_data["invalidParams"]), 1)
        error_message = response_data["invalidParams"][0]
        self.assertEqual(error_message["code"], "invalid")
        self.assertEqual(error_message["name"], "variables.0")
        self.assertEqual(
            error_message["reason"],
            "Unknown component key 'foobar' specified for profile form variable",
        )


@override_settings(LANGUAGE_CODE="en")
class FormEndpointLogicRulesTests(APITestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()

        cls.admin_user = UserFactory.create(
            is_staff=True, user_permissions=("forms.change_form",)
        )

    def setUp(self) -> None:
        super().setUp()

        self.client.force_authenticate(user=self.admin_user)

    def test_create_form_with_logic_rules(self):
        form_definition_uuid = uuid4()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {"nl": {"name": "Create form"}},
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "textField",
                                    "label": "TextField",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                                {
                                    "type": "checkbox",
                                    "key": "checkbox",
                                    "label": "Checkbox",
                                    "hidden": False,
                                    "clearOnHide": False,
                                },
                                {
                                    "type": "datetime",
                                    "key": "dateOfBirth",
                                    "label": "dateOfBirth",
                                },
                                {
                                    "type": "number",
                                    "key": "testNumber",
                                    "label": "testNumber",
                                },
                                {
                                    "type": "number",
                                    "key": "age",
                                    "label": "age",
                                },
                                {
                                    "type": "number",
                                    "key": "income",
                                    "label": "income",
                                },
                                # ensure we can target dotted keys / selectboxes
                                {
                                    "type": "selectboxes",
                                    "key": "foo.bar",
                                    "label": "foo.bar",
                                    "values": [
                                        {"label": "Option 1", "value": "option1"},
                                        {"label": "Option 2", "value": "option2"},
                                    ],
                                },
                                {
                                    "type": "textfield",
                                    "key": "fuu.ber",
                                    "label": "fuu.ber",
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "Form configuratie"}},
                    },
                },
            ],
            "variables": [
                {
                    "name": "Extra_var",
                    "key": "extra_var",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.string,
                },
                {
                    "name": "Can apply",
                    "key": "canApply",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.boolean,
                },
                {
                    "name": "A date",
                    "key": "date_var",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.date,
                },
            ],
            "registrationBackends": [
                {
                    "name": "Email registration",
                    "key": "email-fu",
                    "backend": "email",
                    "options": {
                        "to_emails": ["foo@example.com"],
                    },
                }
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": {"==": [{"var": "checkbox"}, True]},
                    "actions": [
                        {
                            "component": "textField",
                            "action": {
                                "type": "property",
                                "property": {"type": "bool", "value": "hidden"},
                                "value": "",
                                "state": True,
                            },
                        },
                        {
                            "action": {
                                "type": "set-registration-backend",
                                "value": "email-fu",
                            },
                        },
                    ],
                },
                # assert that logic with dates can be saved
                {
                    "order": 1,
                    "jsonLogicTrigger": {
                        ">": [
                            {"date": {"var": "dateOfBirth"}},
                            {"-": [{"today": []}, {"rdelta": [18]}]},
                        ]
                    },
                    "actions": [
                        # checks that primitives can be assigned in the variable action
                        {
                            "variable": "testNumber",
                            "action": {"type": "variable", "value": 3},
                        },
                        # checks that DMN actions can be saved
                        {
                            "action": {
                                "type": LogicActionTypes.evaluate_dmn,
                                "config": {
                                    "plugin_id": "camunda7",
                                    "decision_definition_id": "some-id",
                                    "decision_definition_version": "1",
                                    "input_mapping": [
                                        {
                                            "form_variable": "age",
                                            "dmn_variable": "ageDMN",
                                        },
                                        {
                                            "form_variable": "income",
                                            "dmn_variable": "incomeDMN",
                                        },
                                    ],
                                    "output_mapping": [
                                        {
                                            "form_variable": "canApply",
                                            "dmn_variable": "canApplyDMN",
                                        }
                                    ],
                                },
                            },
                        },
                    ],
                },
                # assert that we can target dotted keys (even with selectboxes)
                {
                    "order": 2,
                    "jsonLogicTrigger": {"==": [{"var": "foo.bar.option1"}, True]},
                    "actions": [],
                },
                {
                    "order": 3,
                    "jsonLogicTrigger": {"==": [{"var": "fuu.ber"}, "test-value"]},
                    "actions": [],
                },
                # asserts that user defined variables can be referenced in triggers
                {
                    "order": 4,
                    "jsonLogicTrigger": {"==": [{"var": "extra_var"}, ""]},
                    "isAdvanced": False,
                    "actions": [
                        # check that ISO-8601 format is accepted
                        {
                            "variable": "date_var",
                            "action": {"type": "variable", "value": "2023-03-07"},
                        },
                    ],
                },
                # asserts that static variables can be referenced in triggers
                {
                    "order": 5,
                    "json_logic_trigger": {"==": [{"var": "language_code"}, "en"]},
                    "isAdvanced": False,
                    "actions": [],
                },
            ],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Form.objects.count(), 1)
        form = Form.objects.get()
        step = form.formstep_set.get()
        self.assertEqual(form.formlogic_set.count(), 6)
        rule_1, rule_2, *_ = form.formlogic_set.order_by("order")
        self.assertQuerySetEqual(rule_1.form_steps.all(), [step])
        self.assertQuerySetEqual(rule_2.form_steps.all(), [step])
        self.assertEqual(rule_2.actions[0]["action"]["value"], 3)
        self.assertEqual(
            rule_2.actions[1]["action"]["type"], LogicActionTypes.evaluate_dmn
        )

    def test_update_form_with_logic_rules(self):
        form = FormFactory.create(generate_minimal_setup=True)
        form_definition = form.formstep_set.get().form_definition
        FormLogicFactory.create(form=form)

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "test-key",
                                    "label": "TextField",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                                {
                                    "type": "checkbox",
                                    "key": "checkbox",
                                    "label": "Checkbox",
                                    "hidden": False,
                                    "clearOnHide": False,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration",
                                "internalName": "Form configuration",
                            },
                            "nl": {
                                "name": "Form configuratie",
                                "internalName": "Form configuratie",
                            },
                        },
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": {"==": [{"var": "checkbox"}, True]},
                    "actions": [
                        {
                            "component": "test-key",
                            "action": {
                                "type": "property",
                                "property": {"type": "bool", "value": "hidden"},
                                "value": "",
                                "state": True,
                            },
                        }
                    ],
                },
            ],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(Form.objects.count(), 1)
        form.refresh_from_db()

        logic_rule = FormLogic.objects.get()
        self.assertEqual(form.formlogic_set.get(), logic_rule)
        self.assertEqual(
            logic_rule.actions,
            [
                {
                    "action": {
                        "type": "property",
                        "state": True,
                        "property": {"type": "bool", "value": "hidden"},
                    },
                    "component": "test-key",
                }
            ],
        )

    def test_trigger_expressions_are_validated(self):
        form = FormFactory.create()
        form_step = FormStepFactory.create(form=form, slug="step-1")
        form_definition = form_step.form_definition

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "textField",
                                    "label": "TextField",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": {"unknownOperator": []},
                    "is_advanced": True,
                    "actions": [],
                },
                # non-advanced logic rules must reference (component) variables
                {
                    "order": 1,
                    "jsonLogicTrigger": {"==": [1, 1]},
                    "is_advanced": False,
                    "actions": [],
                },
                # non-advanced logic rules must reference (component) variables
                {
                    "order": 2,
                    "jsonLogicTrigger": {
                        "==": [
                            {"date": "2022-01-12"},
                            {"-": [{"today": []}, {"rdelta": [18]}]},
                        ]
                    },
                    "is_advanced": False,
                    "actions": [],
                },
            ],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        errors = response.json()["invalidParams"]
        self.assertEqual(len(errors), 3)
        error_0, error_1, error_2 = errors

        with self.subTest(error=0):
            self.assertEqual(
                error_0,
                {
                    "name": "logicRules.0.jsonLogicTrigger",
                    "code": "invalid",
                    "reason": "Invalid JSON logic.",
                },
            )

        with self.subTest(error=1):
            self.assertEqual(error_1["name"], "logicRules.1.jsonLogicTrigger")
            self.assertEqual(error_1["code"], "invalid")

        with self.subTest(error=2):
            self.assertEqual(error_2["name"], "logicRules.2.jsonLogicTrigger")
            self.assertEqual(error_2["code"], "invalid")

    def test_trigger_expressions_are_validated_against_form_configuration(self):
        # some validations can only run during processing because it depends on form
        # components / form variables being set up in an earlier stage
        form = FormFactory.create()
        form_step = FormStepFactory.create(form=form, slug="step-1")
        form_definition = form_step.form_definition
        url = reverse("api:v3:form-detail", kwargs={"uuid": form.uuid})
        data = {
            "translations": {"nl": {"name": "Update form"}},
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "datetime",
                                    "key": "dateOfBirth",
                                    "label": "dateOfBirth",
                                },
                                {
                                    "type": "textfield",
                                    "key": "someValue",
                                    "label": "someValue",
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": {
                        ">": [
                            {"date": {"var": "badVariableReference"}},
                            {"var": ["someValue"]},
                        ]
                    },
                    "is_advanced": False,
                    "actions": [],
                },
                {
                    "order": 1,
                    # Empty comparison component is not allowed
                    "jsonLogicTrigger": {"==": [{"var": "someValue"}, {"var": ""}]},
                    "is_advanced": False,
                    "actions": [],
                },
                {
                    "order": 2,
                    # Empty comparison component is not allowed
                    "jsonLogicTrigger": {"==": [{"var": ""}, {"var": "someValue"}]},
                    "is_advanced": False,
                    "actions": [],
                },
            ],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        errors = response.json()["invalidParams"]
        self.assertEqual(len(errors), 3)

        error_0, error_1, error_2 = errors
        with self.subTest(error=0):
            self.assertEqual(
                error_0,
                {
                    "name": "logicRules.0.jsonLogicTrigger",
                    "code": "invalid",
                    "reason": "The specified variable is not related to the form",
                },
            )

        with self.subTest(error=1):
            self.assertEqual(
                error_1,
                {
                    "name": "logicRules.1.jsonLogicTrigger",
                    "code": "invalid",
                    "reason": "The variable cannot be empty.",
                },
            )

        with self.subTest(error=2):
            self.assertEqual(
                error_2,
                {
                    "name": "logicRules.2.jsonLogicTrigger",
                    "code": "invalid",
                    "reason": "The variable cannot be empty.",
                },
            )

    def test_invalid_dmn_action_configuration_is_validated(self):
        form = FormFactory.create()
        form_step = FormStepFactory.create(form=form, slug="step-1")
        form_definition = form_step.form_definition
        url = reverse("api:v3:form-detail", kwargs={"uuid": form.uuid})
        data = {
            "translations": {"nl": {"name": "Update form"}},
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {"components": []},
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": True,
                    "is_advanced": True,
                    "actions": [
                        {
                            "action": {
                                "type": LogicActionTypes.evaluate_dmn,
                                "config": {},
                            },
                        },
                        {
                            "action": {
                                "type": LogicActionTypes.evaluate_dmn,
                                "config": {
                                    "plugin_id": "",
                                    "decision_definition_id": "",
                                    "decision_definition_version": "",
                                    "input_mapping": [],
                                    "output_mapping": [],
                                },
                            },
                        },
                        {
                            "action": {
                                "type": LogicActionTypes.evaluate_dmn,
                            },
                        },
                    ],
                }
            ],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        errors = response.json()["invalidParams"]
        self.assertEqual(len(errors), 7)
        error_0, error_1, error_2, error_3, error_4, error_5, error_6 = errors

        with self.subTest(error=0):
            self.assertEqual(
                error_0["name"], "logicRules.0.actions.0.action.config.pluginId"
            )
            self.assertEqual(error_0["code"], "required")

        with self.subTest(error=1):
            self.assertEqual(
                error_1["name"],
                "logicRules.0.actions.0.action.config.decisionDefinitionId",
            )
            self.assertEqual(error_1["code"], "required")

        with self.subTest(error=2):
            self.assertEqual(
                error_2["name"], "logicRules.0.actions.0.action.config.inputMapping"
            )
            self.assertEqual(error_2["code"], "required")

        with self.subTest(error=3):
            self.assertEqual(
                error_3["name"], "logicRules.0.actions.0.action.config.outputMapping"
            )
            self.assertEqual(error_3["code"], "required")

        with self.subTest(error=4):
            self.assertEqual(
                error_4["name"], "logicRules.0.actions.1.action.config.pluginId"
            )
            self.assertEqual(error_4["code"], "blank")

        with self.subTest(error=5):
            self.assertEqual(
                error_5["name"],
                "logicRules.0.actions.1.action.config.decisionDefinitionId",
            )
            self.assertEqual(error_5["code"], "blank")

        with self.subTest(error=6):
            self.assertEqual(error_6["name"], "logicRules.0.actions.2.action.config")
            self.assertEqual(error_6["code"], "required")

    def test_component_missing_from_action_and_present_in_form(self):
        form = FormFactory.create()
        form_step = FormStepFactory.create(form=form, slug="step-1")
        form_definition = form_step.form_definition
        FormLogicFactory.create(form=form)

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "textField",
                                    "label": "TextField",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": False,
                    "is_advanced": True,
                    "actions": [
                        {
                            "formStepSlug": form_step.slug,
                            "action": {"type": "disable-next"},
                        }
                    ],
                },
                {
                    "order": 1,
                    "jsonLogicTrigger": True,
                    "is_advanced": True,
                    "actions": [
                        {
                            "component": "",
                            "action": {
                                "type": "property",
                                "property": {"type": "bool", "value": "hidden"},
                                "value": "",
                                "state": True,
                            },
                        }
                    ],
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response_data["code"], "invalid")
        self.assertEqual(
            response_data["invalidParams"][0],
            {
                "name": "logicRules.1.actions.0.component",
                "code": "blank",
                "reason": "This field may not be blank.",
            },
        )

    def test_property_action_must_have_state_set(self):
        form = FormFactory.create()
        form_step = FormStepFactory.create(form=form, slug="step-1")
        form_definition = form_step.form_definition
        url = reverse("api:v3:form-detail", kwargs={"uuid": form.uuid})
        data = {
            "translations": {"nl": {"name": "Update form"}},
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "text1",
                                    "label": "text1",
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": True,
                    "is_advanced": True,
                    "actions": [
                        {
                            "component": "text1",
                            "action": {
                                "name": "Hide element",
                                "type": "property",
                                "property": {"value": "hidden", "type": "bool"},
                                "state": "",  # Empty state!
                            },
                        }
                    ],
                },
            ],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        error = response.json()["invalidParams"][0]

        self.assertEqual(error["name"], "logicRules.0.actions.0.action.state")
        self.assertEqual(error["code"], "blank")

    def test_invalid_component_reference_is_caught_during_validation(self):
        url = reverse("api:v3:form-detail", kwargs={"uuid": uuid4()})
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": str(uuid4()),
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "textField",
                                    "label": "TextField",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": True,
                    "is_advanced": True,
                    "actions": [
                        {
                            "component": "badReference",
                            "action": {
                                "type": "property",
                                "property": {"type": "bool", "value": "hidden"},
                                "value": "",
                                "state": True,
                            },
                        }
                    ],
                },
            ],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response_data = response.json()
        self.assertEqual(response_data["code"], "invalid")
        self.assertEqual(
            response_data["invalidParams"][0],
            {
                "name": "logicRules.0.actions.0.component",
                "code": "invalid",
                "reason": "Could not find the component with key 'badReference'.",
            },
        )

    def test_variable_missing_from_action_and_present_in_form(self):
        form = FormFactory.create()
        form_step = FormStepFactory.create(form=form, slug="step-1")
        form_definition = form_step.form_definition
        FormLogicFactory.create(form=form)

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "textField",
                                    "label": "TextField",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": True,
                    "is_advanced": True,
                    "actions": [
                        {
                            "action": {
                                "type": "variable",
                                "property": {"type": "", "value": ""},
                                "value": "foo",
                            },
                            "variable": "",
                        }
                    ],
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response_data["code"], "invalid")
        self.assertEqual(
            response_data["invalidParams"][0],
            {
                "name": "logicRules.0.actions.0.variable",
                "code": "blank",
                "reason": "You must specify a variable.",
            },
        )

    def test_wrong_variable_provided_in_variable_action(self):
        form = FormFactory.create()
        form_step = FormStepFactory.create(form=form, slug="step-1")
        form_definition = form_step.form_definition
        FormLogicFactory.create(form=form)

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "textField",
                                    "label": "TextField",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": True,
                    "is_advanced": True,
                    "actions": [
                        {
                            "action": {
                                "type": "variable",
                                "property": {"type": "", "value": ""},
                                "value": "foo",
                            },
                            "variable": "wrong",
                        }
                    ],
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response_data["code"], "invalid")
        self.assertEqual(
            response_data["invalidParams"][0],
            {
                "name": "logicRules.0.actions.0.variable",
                "code": "invalid",
                "reason": "Could not find the variable with key 'wrong'.",
            },
        )

    def test_wrong_date_format_in_variable_action(self):
        form = FormFactory.create()
        form_step = FormStepFactory.create(form=form, slug="step-1")
        form_definition = form_step.form_definition
        FormLogicFactory.create(form=form)

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "date",
                                    "key": "date",
                                    "label": "Date",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": True,
                    "is_advanced": True,
                    "actions": [
                        {
                            "action": {
                                "type": "variable",
                                "property": {"type": "", "value": ""},
                                "value": "foo",
                            },
                            "variable": "date",
                        }
                    ],
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response_data["code"], "invalid")
        self.assertEqual(
            response_data["invalidParams"][0],
            {
                "name": "logicRules.0.actions.0.action.value",
                "code": "invalid",
                "reason": (
                    "The value for a date variable must be a string in the format "
                    "yyyy-mm-dd (e.g. 2023-07-03)"
                ),
            },
        )

    @tag("gh-5977")
    def test_layout_components_and_disabled(self):
        form = FormFactory.create()
        form_step = FormStepFactory.create(form=form, slug="step-1")
        form_definition = form_step.form_definition
        FormLogicFactory.create(form=form)

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "fieldset",
                                    "key": "fieldset",
                                    "label": "Fieldset",
                                    "components": [],
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": True,
                    "is_advanced": True,
                    "actions": [
                        {
                            "component": "fieldset",
                            "action": {
                                "type": "property",
                                "property": {
                                    "type": "bool",
                                    "value": "disabled",
                                },
                                "value": "",
                                "state": True,
                            },
                        }
                    ],
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response_data["code"], "invalid")
        self.assertEqual(
            response_data["invalidParams"][0],
            {
                "name": "logicRules.0.actions.0.component",
                "code": "invalid",
                "reason": "You cannot use the 'disabled' property on layout components.",
            },
        )

    def test_missing_form_step_slug_from_action(self):
        form = FormFactory.create()
        form_step = FormStepFactory.create(form=form, slug="step-1")
        form_definition = form_step.form_definition
        FormLogicFactory.create(form=form)

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "fieldset",
                                    "key": "fieldset",
                                    "label": "Fieldset",
                                    "components": [],
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": True,
                    "is_advanced": True,
                    "actions": [
                        {
                            "formStepSlug": None,
                            "action": {"type": LogicActionTypes.disable_next},
                        },
                        {
                            "formStepSlug": None,
                            "action": {"type": LogicActionTypes.step_applicable},
                        },
                        {
                            "formStepSlug": None,
                            "action": {"type": LogicActionTypes.step_not_applicable},
                        },
                    ],
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response_data["code"], "invalid")
        errors = response_data["invalidParams"]
        self.assertEqual(len(errors), 3)
        error_0, error_1, error_2 = errors

        with self.subTest(error=0):
            self.assertEqual(
                error_0,
                {
                    "name": "logicRules.0.actions.0.formStepSlug",
                    "code": "null",
                    "reason": "This field may not be null.",
                },
            )

        with self.subTest(error=1):
            self.assertEqual(
                error_1,
                {
                    "name": "logicRules.0.actions.1.formStepSlug",
                    "code": "null",
                    "reason": "This field may not be null.",
                },
            )

        with self.subTest(error=2):
            self.assertEqual(
                error_2,
                {
                    "name": "logicRules.0.actions.2.formStepSlug",
                    "code": "null",
                    "reason": "This field may not be null.",
                },
            )

    def test_invalid_form_step_slug_in_action(self):
        form = FormFactory.create()
        form_step = FormStepFactory.create(form=form, slug="step-1")
        form_definition = form_step.form_definition
        FormLogicFactory.create(form=form)

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "fieldset",
                                    "key": "fieldset",
                                    "label": "Fieldset",
                                    "components": [],
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": True,
                    "is_advanced": True,
                    "actions": [
                        {
                            "formStepSlug": "wrong",
                            "action": {"type": LogicActionTypes.disable_next},
                        },
                        {
                            "formStepSlug": "wrong",
                            "action": {"type": LogicActionTypes.step_applicable},
                        },
                        {
                            "formStepSlug": "wrong",
                            "action": {"type": LogicActionTypes.step_not_applicable},
                        },
                    ],
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response_data["code"], "invalid")
        errors = response_data["invalidParams"]
        self.assertEqual(len(errors), 3)
        error_0, error_1, error_2 = errors

        with self.subTest(error=0):
            self.assertEqual(
                error_0,
                {
                    "name": "logicRules.0.actions.0.formStepSlug",
                    "code": "invalid",
                    "reason": "Could not find a step with the slug 'wrong'.",
                },
            )

        with self.subTest(error=1):
            self.assertEqual(
                error_1,
                {
                    "name": "logicRules.0.actions.1.formStepSlug",
                    "code": "invalid",
                    "reason": "Could not find a step with the slug 'wrong'.",
                },
            )

        with self.subTest(error=2):
            self.assertEqual(
                error_2,
                {
                    "name": "logicRules.0.actions.2.formStepSlug",
                    "code": "invalid",
                    "reason": "Could not find a step with the slug 'wrong'.",
                },
            )

    def test_valid_action_in_single_step_form(self):
        form = FormFactory.create()
        form_step = FormStepFactory.create(form=form, slug="step-1")
        form_definition = form_step.form_definition
        FormLogicFactory.create(form=form)

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "type": FormTypeChoices.single_step,
            "submission_allowed": SubmissionAllowedChoices.yes,
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "textfield",
                                    "label": "Textfield",
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": True,
                    "is_advanced": True,
                    "actions": [
                        {
                            "variable": "textfield",
                            "action": {
                                "type": "variable",
                                "value": "foo",
                                "property": {"type": "", "value": ""},
                            },
                        }
                    ],
                },
            ],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_invalid_action_in_single_step_form(self):
        form = FormFactory.create()
        form_step = FormStepFactory.create(form=form, slug="step-1")
        form_definition = form_step.form_definition
        FormLogicFactory.create(form=form)

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "type": FormTypeChoices.single_step,
            "submission_allowed": SubmissionAllowedChoices.yes,
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "textfield",
                                    "label": "Textfield",
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": True,
                    "is_advanced": True,
                    "actions": [
                        {
                            "component": "textfield",
                            "action": {
                                "type": "property",
                                "property": {"type": "bool", "value": "hidden"},
                                "value": "",
                                "state": True,
                            },
                            "formStepUuid": "fc52a48d-f289-48b1-b02b-805edeb422c0",
                        }
                    ],
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response_data["code"], "invalid")
        self.assertEqual(
            response_data["invalidParams"][0],
            {
                "name": "logicRules.0.actions.0.type",
                "code": "invalid",
                "reason": "Logic action property is not allowed in single step forms.",
            },
        )

    def test_logic_rules_with_cycles_detected(self):
        form = FormFactory.create(generate_minimal_setup=True)
        form_step = FormStepFactory.create(form=form, slug="step-1")
        form_definition = form_step.form_definition
        FormLogicFactory.create(form=form)

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )

        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "key": "foo",
                                    "type": "textfield",
                                    "label": "Foo",
                                },
                                {
                                    "key": "bar",
                                    "type": "textfield",
                                    "label": "Bar",
                                },
                                {
                                    "key": "baz",
                                    "type": "textfield",
                                    "label": "Baz",
                                },
                                {
                                    "key": "self",
                                    "type": "textfield",
                                    "label": "Self",
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "logicRules": [
                {
                    "jsonLogicTrigger": {"==": [{"var": "self"}, ""]},
                    "description": "Set self",
                    "order": 0,
                    "actions": [
                        {
                            "variable": "self",
                            "action": {"type": "variable", "value": "self"},
                        }
                    ],
                },
                {
                    "jsonLogicTrigger": {"==": [{"var": "foo"}, ""]},
                    "description": "Set bar",
                    "order": 1,
                    "actions": [
                        {
                            "variable": "bar",
                            "action": {"type": "variable", "value": "bar"},
                        }
                    ],
                },
                {
                    "jsonLogicTrigger": {"==": [{"var": "bar"}, ""]},
                    "description": "Set baz",
                    "order": 2,
                    "actions": [
                        {
                            "variable": "baz",
                            "action": {"type": "variable", "value": "baz"},
                        }
                    ],
                },
                {
                    "jsonLogicTrigger": {"==": [{"var": "baz"}, ""]},
                    "description": "Set foo",
                    "order": 3,
                    "actions": [
                        {
                            "variable": "foo",
                            "action": {"type": "variable", "value": "foo"},
                        }
                    ],
                },
            ],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

        expected_error = [
            {
                "name": "0.jsonLogicTrigger",
                "code": "cycles-detected",
                "reason": _(
                    "Rule contains cycles through variable(s): {variables}."
                ).format(variables="self"),
            },
            {
                "name": "1.jsonLogicTrigger",
                "code": "cycles-detected",
                "reason": _(
                    "Rule contains cycles through variable(s): {variables}."
                ).format(variables="bar, baz, foo"),
            },
            {
                "name": "2.jsonLogicTrigger",
                "code": "cycles-detected",
                "reason": _(
                    "Rule contains cycles through variable(s): {variables}."
                ).format(variables="bar, baz, foo"),
            },
            {
                "name": "3.jsonLogicTrigger",
                "code": "cycles-detected",
                "reason": _(
                    "Rule contains cycles through variable(s): {variables}."
                ).format(variables="bar, baz, foo"),
            },
        ]
        self.assertEqual(response.json()["invalidParams"], expected_error)

    def test_validation_reports_multiple_errors(self):
        form = FormFactory.create()
        form_step = FormStepFactory.create(form=form, slug="step-1")
        form_definition = form_step.form_definition
        FormLogicFactory.create(form=form)

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "fieldset",
                                    "key": "fieldset",
                                    "label": "Fieldset",
                                    "components": [],
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": True,
                    "is_advanced": True,
                    "actions": [
                        {
                            "component": "",
                            "formStepSlug": "",
                            "action": {
                                "type": LogicActionTypes.disable_next,
                                "property": {"type": "", "value": ""},
                                "value": "",
                            },
                        },
                        {
                            "variable": "",
                            "action": {
                                "type": "variable",
                                "value": 42,
                            },
                        },
                    ],
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response_data["code"], "invalid")
        self.assertEqual(
            response_data["invalidParams"][0],
            {
                "name": "logicRules.0.actions.0.formStepSlug",
                "code": "blank",
                "reason": "This field may not be blank.",
            },
        )
        self.assertEqual(
            response_data["invalidParams"][1],
            {
                "name": "logicRules.0.actions.1.variable",
                "code": "blank",
                "reason": "You must specify a variable.",
            },
        )

    def test_validates_service_fetch_configuration(self):
        form = FormFactory.create()
        form_step = FormStepFactory.create(form=form, slug="step-1")
        form_definition = form_step.form_definition
        FormLogicFactory.create(form=form)

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "textfield",
                                    "label": "textfield",
                                },
                            ],
                        },
                        "translations": {"nl": {"name": "form definition 1"}},
                    },
                },
            ],
            "variables": [
                {
                    "name": "Service fetch",
                    "key": "serviceFetch",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.object,
                    "serviceFetchConfiguration": None,
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": True,
                    "is_advanced": True,
                    "actions": [
                        {
                            "action": {
                                "type": "fetch-from-service",
                                "value": "",
                            },
                            "variable": "serviceFetch",
                        },
                        {
                            "action": {
                                "type": "fetch-from-service",
                                "value": "",
                            },
                            "variable": "",
                        },
                        {
                            "action": {
                                "type": "fetch-from-service",
                                "value": "",
                            },
                            "variable": "badReference",
                        },
                    ],
                },
            ],
        }
        response = self.client.put(url, data=data)
        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response_data["code"], "invalid")

        self.assertEqual(len(invalid_params := response_data["invalidParams"]), 3)

        error_1, error_2, error_3 = invalid_params
        with self.subTest(error=error_1):
            self.assertEqual(error_1["name"], "logicRules.0.actions.0.variable")
            self.assertEqual(error_1["code"], "invalid")

        with self.subTest(error=error_2):
            self.assertEqual(error_2["name"], "logicRules.0.actions.1.variable")
            self.assertEqual(error_2["code"], "blank")

        with self.subTest(error=error_3):
            self.assertEqual(error_3["name"], "logicRules.0.actions.2.variable")
            self.assertEqual(error_3["code"], "invalid")

    def test_form_with_disable_next_action(self):
        form = FormFactory.create(generate_minimal_setup=True)
        form_definition = form.formstep_set.get().form_definition
        FormLogicFactory.create(form=form)

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "test-key",
                                    "label": "TextField",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                                {
                                    "type": "checkbox",
                                    "key": "checkbox",
                                    "label": "Checkbox",
                                    "hidden": False,
                                    "clearOnHide": False,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration",
                                "internalName": "Form configuration",
                            },
                            "nl": {
                                "name": "Form configuratie",
                                "internalName": "Form configuratie",
                            },
                        },
                    },
                },
            ],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": {"==": [0, 1]},
                    "isAdvanced": True,
                    "actions": [
                        {
                            "formStepSlug": "step-1",
                            "action": {"type": "disable-next"},
                        },
                    ],
                },
                {
                    "order": 1,
                    "jsonLogicTrigger": {"==": [0, 2]},
                    "isAdvanced": True,
                    "actions": [
                        {
                            "formStepSlug": "step-1",
                            "action": {"type": "step-not-applicable"},
                        },
                    ],
                },
                {
                    "order": 2,
                    "jsonLogicTrigger": {"==": [0, 3]},
                    "isAdvanced": True,
                    "actions": [
                        {
                            "formStepSlug": "step-1",
                            "action": {"type": "step-applicable"},
                        },
                    ],
                },
            ],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    @tag("gh-6723")
    def test_clear_logic_rules(self):
        form = FormFactory.create(generate_minimal_setup=True)
        form_definition = form.formstep_set.get().form_definition
        FormLogicFactory.create(form=form)

        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )
        data = {
            "translations": {
                "nl": {"name": "Update form"},
                "en": {"name": "Update form"},
            },
            "slug": "update-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition.uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "test-key",
                                    "label": "TextField",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration",
                                "internalName": "Form configuration",
                            },
                            "nl": {
                                "name": "Form configuratie",
                                "internalName": "Form configuratie",
                            },
                        },
                    },
                },
            ],
            "logicRules": [],
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        form.refresh_from_db()
        self.assertFalse(form.formlogic_set.exists())

    def test_cannot_add_logic_rules_to_appointment_form(self):
        config = AppointmentsConfig.get_solo()
        config.plugin = "demo"
        config.save()
        self.addCleanup(AppointmentsConfig.clear_cache)
        form = FormFactory.create(is_appointment_form=True)
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )

        data = {
            "translations": {
                "nl": {"name": "Appiontment form"},
                "en": {"name": "Appiontment form"},
            },
            "slug": "appointment-form",
            "type": FormTypeChoices.appointment,
            "steps": [],
            "logicRules": [
                {
                    "order": 0,
                    "jsonLogicTrigger": True,
                    "isAdvanced": True,
                    "actions": [],
                }
            ],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        error = response.json()["invalidParams"][0]
        self.assertEqual(error["name"], "logicRules")
        self.assertEqual(error["code"], "invalid")
        self.assertEqual(
            error["reason"], _("Appointment forms cannot have logic rules.")
        )

    def test_update_appointment_form(self):
        # regression test for the gh-6723 fix
        config = AppointmentsConfig.get_solo()
        config.plugin = "demo"
        config.save()
        self.addCleanup(AppointmentsConfig.clear_cache)
        form = FormFactory.create(is_appointment_form=True)
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": form.uuid},
        )

        data = {
            "translations": {
                "nl": {"name": "Appiontment form"},
                "en": {"name": "Appiontment form"},
            },
            "slug": "appointment-form",
            "type": FormTypeChoices.appointment,
            "steps": [],
            "logicRules": [],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)


@override_settings(LANGUAGE_CODE="en")
class FormEndpointPricingLogicTests(ParametrizedTestCase, APITestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()

        cls.admin_user = UserFactory.create(
            is_staff=True, user_permissions=("forms.change_form",)
        )

    def setUp(self) -> None:
        super().setUp()

        self.client.force_authenticate(user=self.admin_user)

    def test_price_logic_variable_reference_points_to_existing_variable(self):
        form_definition_uuid = uuid4()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "priceVariableKey": "bad-reference",
            "variables": [],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response_data = response.json()
        self.assertEqual(response_data["code"], "invalid")

        self.assertEqual(len(invalid_params := response_data["invalidParams"]), 1)

        error = invalid_params[0]
        self.assertEqual(error["name"], "priceVariableKey")
        self.assertEqual(error["code"], "invalid")

    @parametrize(
        "data_type",
        [
            value
            for value in FormVariableDataTypes
            if value
            not in (
                FormVariableDataTypes.float,
                FormVariableDataTypes.int,
                # special markers...
                FormVariableDataTypes.editgrid,
                FormVariableDataTypes.partners,
                FormVariableDataTypes.children,
            )
        ],
    )
    def test_validate_datatype_of_price_logic_variable(
        self, data_type: FormVariableDataTypes
    ):
        form_definition_uuid = uuid4()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "priceVariableKey": "price",
            "variables": [
                {
                    "name": "Price",
                    "key": "price",
                    "source": FormVariableSources.user_defined,
                    "dataType": data_type,
                }
            ],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response_data = response.json()
        self.assertEqual(response_data["code"], "invalid")

        self.assertEqual(len(invalid_params := response_data["invalidParams"]), 1)

        error = invalid_params[0]
        self.assertEqual(error["name"], "priceVariableKey")
        self.assertEqual(error["code"], "invalid")

    def test_variable_has_proper_initial_value(self):
        form_definition_uuid = uuid4()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "configuration": {
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "component1",
                                    "label": "component1",
                                    "hidden": False,
                                    "clearOnHide": True,
                                },
                            ],
                        },
                        "translations": {
                            "en": {
                                "name": "Form configuration 1",
                                "internalName": "Form configuration 1",
                            },
                            "nl": {
                                "name": "Form configuratie 1",
                                "internalName": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "priceVariableKey": "price",
            "variables": [
                {
                    "name": "Price",
                    "key": "price",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.float,
                    "initialValue": None,
                }
            ],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response_data = response.json()
        self.assertEqual(response_data["code"], "invalid")

        self.assertEqual(len(invalid_params := response_data["invalidParams"]), 1)

        error = invalid_params[0]
        self.assertEqual(error["name"], "priceVariableKey")
        self.assertEqual(error["code"], "invalid")

    def test_price_logic_variable_not_supported_using_external_product(self):
        product = ProductFactory.create(
            product_source=ProductSourceChoices.open_product,
            producttype_uuid=uuid4(),
            price=None,
        )
        form_definition_uuid = uuid4()
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "slug": "create-form",
            "steps": [
                {
                    "slug": "step-1",
                    "formDefinition": {
                        "uuid": form_definition_uuid,
                        "configuration": {
                            "components": [],
                        },
                        "translations": {
                            "nl": {
                                "name": "Form configuratie 1",
                            },
                        },
                    },
                },
            ],
            "translations": {
                "nl": {"name": "Create form"},
            },
            "priceVariableKey": "price",
            "variables": [
                {
                    "name": "Price",
                    "key": "price",
                    "source": FormVariableSources.user_defined,
                    "dataType": FormVariableDataTypes.float,
                    "initialValue": 20,
                }
            ],
            "product": str(product.uuid),
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response_data = response.json()
        self.assertEqual(response_data["code"], "invalid")

        self.assertEqual(len(invalid_params := response_data["invalidParams"]), 1)

        error = invalid_params[0]
        self.assertEqual(error["name"], "priceVariableKey")
        self.assertEqual(error["code"], "invalid")
        self.assertEqual(
            error["reason"],
            _("Price variable cannot be specified using external products."),
        )


class FormEndpointAccessTests(APITestCase):
    def test_non_staff_user(self):
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "steps": [],
        }

        non_staff_user = UserFactory.create(is_staff=False, user_permissions=())
        self.client.force_login(non_staff_user)
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(Form.objects.count(), 0)

    def test_staff_missing_permission(self):
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "steps": [],
        }

        non_staff_user = UserFactory.create(is_staff=True, user_permissions=())
        self.client.force_login(non_staff_user)
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(Form.objects.count(), 0)

    def test_anonymous_user(self):
        url = reverse(
            "api:v3:form-detail",
            kwargs={"uuid": "559812e7-9bff-4142-ab41-0cc8cf4e5e32"},
        )
        data = {
            "translations": {
                "nl": {"name": "Create form"},
                "en": {"name": "Create form"},
            },
            "slug": "create-form",
            "steps": [],
        }

        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(Form.objects.count(), 0)


def create_or_update_form(
    user: User, form_uuid: UUID, form_data: JSONObject
) -> Response:
    url = reverse(
        "api:v3:form-detail",
        kwargs={"uuid": str(form_uuid)},
    )
    client = APIClient(raise_request_exception=False)
    client.force_authenticate(user=user)
    return client.put(url, data=form_data)  # pyright: ignore[reportReturnType]


def close_db_connections(future: Future) -> None:
    connections.close_all()


_original_form_serializer_save = FormSerializer.save


def _slow_form_serializer_save(self, **kwargs):
    # Execute the real save (which acquires the row locks), then hold the
    # (still open) transaction for a while so that the concurrent request is
    # guaranteed to run into the locked rows.
    result = _original_form_serializer_save(self, **kwargs)
    time.sleep(0.5)
    return result


@patch(
    "openforms.forms.api.v3.viewsets.FormSerializer.save",
    new=_slow_form_serializer_save,
)
class FormEndpointConcurrentTests(APITransactionTestCase):
    maxDiff = None

    def test_create_form_with_definitions_with_update(self):
        """
        Test that updating the same form definition, by creating two forms
        concurrently, is not possible.
        """
        form_definition = FormDefinitionFactory.create(is_reusable=True)

        user_1 = UserFactory.create(
            is_staff=True, user_permissions=("forms.change_form",)
        )
        user_2 = UserFactory.create(
            is_staff=True, user_permissions=("forms.change_form",)
        )

        test_data = (
            (
                user_1,
                uuid4(),
                {
                    "name": "Create form",
                    "slug": "create-form-1",
                    "steps": [
                        {
                            "slug": "step-1",
                            "formDefinition": {
                                "uuid": str(form_definition.uuid),
                                "isReusable": True,
                                "loginRequired": True,
                                "configuration": {
                                    "components": [
                                        {
                                            "type": "textfield",
                                            "key": "component1",
                                            "label": "component1",
                                            "hidden": False,
                                            "clearOnHide": True,
                                        },
                                    ],
                                },
                                "translations": {
                                    "en": {
                                        "name": "Form configuration 1",
                                        "internalName": "Form configuration 1",
                                    },
                                    "nl": {
                                        "name": "Form configuratie 1",
                                        "internalName": "Form configuratie 1",
                                    },
                                },
                            },
                        }
                    ],
                },
            ),
            (
                user_2,
                uuid4(),
                {
                    "name": "Create form",
                    "slug": "create-form-2",
                    "steps": [
                        {
                            "slug": "step-1",
                            "formDefinition": {
                                "uuid": str(form_definition.uuid),
                                "isReusable": True,
                                "loginRequired": True,
                                "configuration": {
                                    "components": [
                                        {
                                            "type": "textfield",
                                            "key": "component2",
                                            "label": "component2",
                                            "hidden": False,
                                            "clearOnHide": True,
                                        },
                                    ],
                                },
                                "translations": {
                                    "en": {
                                        "name": "Form configuration 1",
                                        "internalName": "Form configuration 1",
                                    },
                                    "nl": {
                                        "name": "Form configuratie 1",
                                        "internalName": "Form configuratie 1",
                                    },
                                },
                            },
                        }
                    ],
                },
            ),
        )

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = []
            for user, form_uuid, form_data in test_data:
                future = executor.submit(
                    create_or_update_form, user, form_uuid, form_data
                )
                future.add_done_callback(close_db_connections)
                futures.append(future)

            responses = [future.result() for future in as_completed(futures)]

        error_responses = [
            response
            for response in responses
            if response.status_code == status.HTTP_409_CONFLICT
        ]
        success_responses = [
            response
            for response in responses
            if response.status_code == status.HTTP_201_CREATED
        ]
        self.assertEqual(len(error_responses), 1)
        self.assertEqual(len(success_responses), 1)
        response_data = success_responses[0].json()
        successfull_form_definition = response_data["steps"][0]["formDefinition"][
            "configuration"
        ]
        assert isinstance(successfull_form_definition, dict)

        form = Form.objects.get()

        # form step
        form_step = form.formstep_set.get()
        self.assertEqual(form_step.order, 0)
        self.assertEqual(form_step.slug, "step-1")

        # step form definition
        step_form_definition = form_step.form_definition
        self.assertEqual(step_form_definition.uuid, form_definition.uuid)
        self.assertTrue(step_form_definition.login_required)

        returned_component = successfull_form_definition["components"][0]
        for key, expected in step_form_definition.configuration["components"][
            0
        ].items():
            self.assertEqual(returned_component[key], expected)

    def test_update_form_definitions(self):
        """
        Test that updating the same form definition, by updating two forms
        concurrently, is not possible.
        """
        form_definition = FormDefinitionFactory.create(
            configuration={
                "components": [
                    {
                        "type": "textfield",
                        "key": "textfield",
                        "label": "textfield",
                    }
                ]
            },
            is_reusable=True,
            uuid=uuid4(),
        )
        form_1, form_2 = FormFactory.create_batch(
            2, formstep__form_definition=form_definition
        )
        user_1, user_2 = UserFactory.create_batch(
            2, is_staff=True, user_permissions=("forms.change_form",)
        )

        test_data = (
            (
                user_1,
                form_1.uuid,
                {
                    "name": "Update form",
                    "slug": "update-form-1",
                    "steps": [
                        {
                            "slug": "step-1",
                            "formDefinition": {
                                "uuid": str(form_definition.uuid),
                                "isReusable": True,
                                "loginRequired": True,
                                "configuration": {
                                    "components": [
                                        {
                                            "type": "textfield",
                                            "key": "component1",
                                            "label": "component1",
                                            "hidden": False,
                                            "clearOnHide": True,
                                        },
                                    ],
                                },
                                "translations": {
                                    "en": {
                                        "name": "Form configuration 1",
                                        "internalName": "Form configuration 1",
                                    },
                                    "nl": {
                                        "name": "Form configuratie 1",
                                        "internalName": "Form configuratie 1",
                                    },
                                },
                            },
                        }
                    ],
                },
            ),
            (
                user_2,
                form_2.uuid,
                {
                    "name": "Update form",
                    "slug": "update-form-2",
                    "steps": [
                        {
                            "slug": "step-1",
                            "formDefinition": {
                                "uuid": str(form_definition.uuid),
                                "isReusable": True,
                                "loginRequired": True,
                                "configuration": {
                                    "components": [
                                        {
                                            "type": "textfield",
                                            "key": "component2",
                                            "label": "component2",
                                            "hidden": False,
                                            "clearOnHide": True,
                                        },
                                    ],
                                },
                                "translations": {
                                    "en": {
                                        "name": "Form configuration 1",
                                        "internalName": "Form configuration 1",
                                    },
                                    "nl": {
                                        "name": "Form configuratie 1",
                                        "internalName": "Form configuratie 1",
                                    },
                                },
                            },
                        }
                    ],
                },
            ),
        )

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = []
            for user, form_uuid, form_data in test_data:
                future = executor.submit(
                    create_or_update_form, user, form_uuid, form_data
                )
                future.add_done_callback(close_db_connections)
                futures.append(future)

            responses = [future.result() for future in as_completed(futures)]

        error_responses = [
            response
            for response in responses
            if response.status_code == status.HTTP_409_CONFLICT
        ]
        success_responses = [
            response
            for response in responses
            if response.status_code == status.HTTP_200_OK
        ]
        self.assertEqual(len(error_responses), 1)
        self.assertEqual(len(success_responses), 1)
        response_data = success_responses[0].json()
        successfull_form_definition = response_data["steps"][0]["formDefinition"][
            "configuration"
        ]
        assert isinstance(successfull_form_definition, dict)

        self.assertEqual(Form.objects.count(), 2)
        forms_by_uuid = {str(form.uuid): form for form in (form_1, form_2)}
        updated_form = forms_by_uuid.get(response_data["uuid"])
        assert updated_form, "Unknown form was updated"
        updated_form.refresh_from_db()

        # form step
        form_step = updated_form.formstep_set.get()
        self.assertEqual(form_step.order, 0)
        self.assertEqual(form_step.slug, "step-1")

        # step form definition
        self.assertEqual(form_step.form_definition, form_definition)
        step_form_definition = form_step.form_definition
        returned_component = successfull_form_definition["components"][0]
        for key, expected in step_form_definition.configuration["components"][
            0
        ].items():
            self.assertEqual(returned_component[key], expected)
        self.assertEqual(FormDefinition.objects.count(), 1)
