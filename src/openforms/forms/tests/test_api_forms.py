import base64
import copy
import uuid
from unittest.mock import patch
from uuid import UUID

from django.conf import settings
from django.contrib.auth.models import AnonymousUser, Permission
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings, tag
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext as _

from digid_eherkenning.choices import DigiDAssuranceLevels
from hypothesis import example, given, strategies as st
from hypothesis.extra.django import TestCase as HypothesisTestCase
from maykin_api_clients.contrib.open_product.product_types.product_types import (
    ProductTypeContent,
)
from rest_framework import status
from rest_framework.test import APIRequestFactory, APITestCase

from csp_post_processor.constants import NONCE_HTTP_HEADER
from openforms.accounts.tests.factories import StaffUserFactory, UserFactory
from openforms.appointments.models import AppointmentsConfig
from openforms.config.models import GlobalConfiguration
from openforms.emails.tests.factories import ConfirmationEmailTemplateFactory
from openforms.products.constants import ProductSourceChoices
from openforms.products.models import ProductConfiguration
from openforms.products.tests.factories import OpenProductServiceFactory, ProductFactory
from openforms.utils.tests.vcr import OFVCRMixin

from ..api.serializers import FormSerializer
from ..constants import FormTypeChoices, StatementCheckboxChoices
from ..models import Form
from ..products import get_product_details
from .factories import FormDefinitionFactory, FormFactory, FormStepFactory

PIXEL_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02"
    b"\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00\x00\x04\x00\x01"
    b"\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
)
VALID_MARKDOWN_SAMPLES = st.sampled_from(
    [
        "# Heading",
        "## Sub",
        "**bold**",
        "*italic*",
        "`code`",
        "- item",
        "1. item",
        "> quote",
        "[link](http://example.com)",
        "![img](http://example.com/a.png)",
        "---",
        "```\ncode\n```",
        "| a | b |\n|---|---|\n| 1 | 2 |",
    ]
)
UNSAFE_HTML_SAMPLES = st.sampled_from(
    [
        "<script>alert(1)</script>",
        "<iframe src='https://evil.com'></iframe>",
        "<img src=x onerror=alert(1)>",
        "<style>body{display:none}</style>",
        '<a href="javascript:alert(1)">x</a>',
        "<div onclick='x()'>hi</div>",
    ]
)


class FormSerializerTests(APITestCase):
    def test_public_fields_meta_exist_in_fields_meta(self):
        # catch changes
        for field in FormSerializer.Meta.public_fields:
            with self.subTest(field=field):
                self.assertIn(field, FormSerializer.Meta.fields)

    def test_get_fields_is_filtered_for_non_staff(self):
        request = APIRequestFactory().get("/")
        request.user = UserFactory()

        serializer = FormSerializer(context={"request": request})
        fields = serializer.get_fields()

        # everything returned by get_fields() should exist in Meta.public_fields
        for field in fields.keys():
            with self.subTest(field=field):
                self.assertIn(field, FormSerializer.Meta.public_fields)

    def test_get_fields_is_not_filtered_for_staff(self):
        request = APIRequestFactory().get("/")
        request.user = StaffUserFactory()

        serializer = FormSerializer(context={"request": request})
        fields = serializer.get_fields()

        # everything returned by get_fields() should exist in Meta.fields
        for field in fields.keys():
            with self.subTest(field=field):
                self.assertIn(field, FormSerializer.Meta.fields)

    def test_get_resume_link_lifetime(self):
        form1 = FormFactory.create(
            incomplete_submissions_removal_limit=7, all_submissions_removal_limit=10
        )
        form2 = FormFactory.create(
            incomplete_submissions_removal_limit=7, all_submissions_removal_limit=5
        )

        url1 = reverse("api:form-detail", kwargs={"uuid_or_slug": form1.slug})
        url2 = reverse("api:form-detail", kwargs={"uuid_or_slug": form2.slug})

        response_data1 = self.client.get(url1).json()
        response_data2 = self.client.get(url2).json()

        with self.subTest("All submissions > incomplete submission"):
            self.assertEqual(response_data1["resumeLinkLifetime"], 7)

        with self.subTest("All submissions < incomplete submission"):
            self.assertEqual(response_data2["resumeLinkLifetime"], 5)

        form3 = FormFactory.create(incomplete_submissions_removal_limit=7)
        url3 = reverse("api:form-detail", kwargs={"uuid_or_slug": form3.slug})

        with patch(
            "openforms.forms.api.serializers.form.GlobalConfiguration.get_solo",
            return_value=GlobalConfiguration(all_submissions_removal_limit=10),
        ):
            response_data3 = self.client.get(url3).json()

        with self.subTest("Global > form specific"):
            self.assertEqual(response_data3["resumeLinkLifetime"], 7)

        with patch(
            "openforms.forms.api.serializers.form.GlobalConfiguration.get_solo",
            return_value=GlobalConfiguration(all_submissions_removal_limit=5),
        ):
            response_data4 = self.client.get(url3).json()

        with self.subTest("Global < form specific"):
            self.assertEqual(response_data4["resumeLinkLifetime"], 5)

        form4 = FormFactory.create()
        url4 = reverse("api:form-detail", kwargs={"uuid_or_slug": form4.slug})

        with patch(
            "openforms.forms.api.serializers.form.GlobalConfiguration.get_solo",
            return_value=GlobalConfiguration(incomplete_submissions_removal_limit=7),
        ):
            response_data5 = self.client.get(url4).json()

        with self.subTest("No form specific setting"):
            self.assertEqual(response_data5["resumeLinkLifetime"], 7)

    @override_settings(LANGUAGE_CODE="en")
    def test_statement_checkboxes_configuration_defaults(self):
        request = APIRequestFactory().get("/")
        request.user = AnonymousUser()
        config = GlobalConfiguration(
            ask_privacy_consent=True,
            privacy_policy_url="http://example-privacy.com",
            privacy_policy_label="I read the {% privacy_policy %}",
            ask_statement_of_truth=True,
            statement_of_truth_label="I am honest",
        )
        form = FormFactory.create()
        with patch(
            "openforms.forms.api.serializers.form.GlobalConfiguration.get_solo",
            return_value=config,
        ):
            serializer = FormSerializer(instance=form, context={"request": request})
            configuration = serializer.data["submission_statements_configuration"]

        self.assertEqual(len(configuration), 2)
        privacy_checkbox, truth_checkbox = configuration

        with self.subTest("privacy_checkbox"):
            self.assertTrue(privacy_checkbox["validate"]["required"])
            self.assertHTMLEqual(
                'I read the <a href="http://example-privacy.com" target="_blank" '
                'rel="noreferrer noopener">privacy policy</a>',
                privacy_checkbox["label"],
            )
            self.assertEqual(privacy_checkbox["key"], "privacyPolicyAccepted")

        with self.subTest("truth_checkbox"):
            self.assertTrue(truth_checkbox["validate"]["required"])
            self.assertHTMLEqual(
                "I am honest",
                truth_checkbox["label"],
            )
            self.assertEqual(truth_checkbox["key"], "statementOfTruthAccepted")

    @override_settings(LANGUAGE_CODE="en")
    def test_statement_checkboxes_configuration_not_required_with_overrides(self):
        request = APIRequestFactory().get("/")
        request.user = AnonymousUser()
        config = GlobalConfiguration(
            ask_privacy_consent=False, ask_statement_of_truth=False
        )
        form = FormFactory.create(
            ask_privacy_consent=StatementCheckboxChoices.required,
            ask_statement_of_truth=StatementCheckboxChoices.required,
        )
        with patch(
            "openforms.forms.api.serializers.form.GlobalConfiguration.get_solo",
            return_value=config,
        ):
            serializer = FormSerializer(instance=form, context={"request": request})
            configuration = serializer.data["submission_statements_configuration"]

        self.assertEqual(len(configuration), 2)
        privacy_checkbox, truth_checkbox = configuration

        with self.subTest("privacy_checkbox"):
            self.assertTrue(privacy_checkbox["validate"]["required"])
            self.assertEqual(privacy_checkbox["key"], "privacyPolicyAccepted")

        with self.subTest("truth_checkbox"):
            self.assertTrue(truth_checkbox["validate"]["required"])
            self.assertEqual(truth_checkbox["key"], "statementOfTruthAccepted")

    @override_settings(LANGUAGE_CODE="en")
    def test_statement_checkboxes_configuration_required_with_overrides(self):
        request = APIRequestFactory().get("/")
        request.user = AnonymousUser()
        config = GlobalConfiguration(
            ask_privacy_consent=True, ask_statement_of_truth=True
        )
        form = FormFactory.create(
            ask_privacy_consent=StatementCheckboxChoices.disabled,
            ask_statement_of_truth=StatementCheckboxChoices.disabled,
        )
        with patch(
            "openforms.forms.api.serializers.form.GlobalConfiguration.get_solo",
            return_value=config,
        ):
            serializer = FormSerializer(instance=form, context={"request": request})
            configuration = serializer.data["submission_statements_configuration"]

        self.assertEqual(len(configuration), 2)
        privacy_checkbox, truth_checkbox = configuration

        with self.subTest("privacy_checkbox"):
            self.assertFalse(privacy_checkbox["validate"]["required"])
            self.assertEqual(privacy_checkbox["key"], "privacyPolicyAccepted")

        with self.subTest("truth_checkbox"):
            self.assertFalse(truth_checkbox["validate"]["required"])
            self.assertEqual(truth_checkbox["key"], "statementOfTruthAccepted")


class FormsAPITests(APITestCase):
    def setUp(self):
        super().setUp()

        self.user = UserFactory.create()
        self.client.force_authenticate(user=self.user)
        self.addCleanup(GlobalConfiguration.clear_cache)

    def test_list_anon(self):
        self.client.logout()

        FormFactory.create_batch(2)
        FormFactory.create(active=False)
        FormFactory.create(deleted_=True)

        url = reverse("api:form-list")
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_list_staff(self):
        FormFactory.create_batch(2)
        FormFactory.create(active=False)
        FormFactory.create(deleted_=True)

        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-list")
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_list_non_staff_with_permission(self):
        FormFactory.create_batch(2)
        FormFactory.create(active=False)
        FormFactory.create(deleted_=True)

        self.user.user_permissions.add(Permission.objects.get(codename="view_form"))
        self.user.is_staff = False
        self.user.save()

        url = reverse("api:form-list")
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # two forms are hidden
        self.assertEqual(len(response.json()), 2)

    def test_list_staff_with_permission(self):
        FormFactory.create_batch(2)
        FormFactory.create(active=False)
        FormFactory.create(deleted_=True)

        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-list")
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # show all forms excl deleted
        self.assertEqual(len(response.json()), 3)

    def test_logo_details(self):
        form = FormFactory.create(authentication_backend="digid")
        form_definition = FormDefinitionFactory.create()
        FormStepFactory.create(form=form, form_definition=form_definition)

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        logo = response.data["login_options"][0]["logo"]
        self.assertEqual(logo["title"], "DigiD")
        self.assertEqual(
            logo["image_src"], "http://testserver/static/img/digid-46x46.png"
        )
        self.assertEqual(logo["href"], "https://www.digid.nl/")
        self.assertEqual(logo["appearance"], "dark")

    def test_include_confirmation_page_content_in_pdf_exposed(self):
        """Assert that the option to include the confirmation page content in the
        submission PDF is exposed via the API if and only if the client is staff"""
        form = FormFactory.create(
            include_confirmation_page_content_in_pdf=False,
        )
        form_definition = FormDefinitionFactory.create()
        FormStepFactory.create(form=form, form_definition=form_definition)

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})

        # non-staff users don't have access to the relevant info
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.assertNotIn("includeConfirmationPageContentInPdf", response.json())

        # staff users have access to the relevant info
        self.user.is_staff = True
        self.user.save()

        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.assertIn("includeConfirmationPageContentInPdf", response.json())

    def test_non_staff_cant_access_deleted_form(self):
        form = FormFactory.create(deleted_=True)

        response = self.client.get(
            reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid}),
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_staff_cant_access_deleted_form(self):
        form = FormFactory.create(deleted_=True)

        response = self.client.get(
            reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid}),
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_retrieve_form_by_uuid(self):
        form = FormFactory.create()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["uuid"], str(form.uuid))

    def test_retrieve_form_by_slug(self):
        form = FormFactory.create()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.slug})

        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["slug"], form.slug)

    def test_not_retrieve_inactive_anon(self):
        self.client.logout()
        form = FormFactory.create(active=False)

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_retrieve_inactive_staff(self):
        form = FormFactory.create(active=False)

        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_retrieve_detailed_product_information(self):
        product_uuid = uuid.uuid4()
        product = ProductFactory.create(
            product_source=ProductSourceChoices.open_product,
            uuid=product_uuid,
            producttype_uuid=str(product_uuid),
            name="Open Product product",
            price=None,
        )
        product_url = reverse("api:product-detail", kwargs={"uuid": product.uuid})
        form = FormFactory.create(product=product)

        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        response = self.client.get(
            reverse("api:form-detail", kwargs={"uuid_or_slug": form.slug})
        )
        response_data = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response_data["product"],
            {
                "url": f"http://testserver{product_url}",
                "productSource": ProductSourceChoices.open_product,
            },
        )

    def test_not_retrieve_deleted_anon(self):
        self.client.logout()
        form = FormFactory.create(deleted_=True)

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_not_retrieve_deleted(self):
        form = FormFactory.create(deleted_=True)

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_retrieve_deleted_staff(self):
        form = FormFactory.create(deleted_=True)
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_create_form_successful(self):
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()
        url = reverse("api:form-list")
        data = {
            "name": "Test Post Form",
            "slug": "test-post-form",
            "auth_backends": [
                {
                    "backend": "digid",
                }
            ],
            "internal_remarks": "Remark 1",
        }
        response = self.client.post(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Form.objects.count(), 1)
        form = Form.objects.get()
        self.assertEqual(form.name, "Test Post Form")
        self.assertEqual(form.slug, "test-post-form")
        self.assertEqual(form.internal_remarks, "Remark 1")

    @patch(
        "openforms.api.exception_handling.uuid.uuid4",
        return_value="95a55a81-d316-44e8-b090-0519dd21be5f",
    )
    def test_create_form_unsuccessful_with_bad_data(self, _mock):
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()
        url = reverse("api:form-list")
        data = {
            "bad": "data",
        }
        response = self.client.post(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Form.objects.exists())
        self.assertEqual(
            response.json(),
            {
                "type": "http://testserver/fouten/ValidationError/",
                "code": "invalid",
                "title": _("Invalid input."),
                "status": 400,
                "detail": "",
                "instance": "urn:uuid:95a55a81-d316-44e8-b090-0519dd21be5f",
                "invalidParams": [
                    {
                        "name": "name",
                        "code": "required",
                        "reason": _("This field is required."),
                    },
                    {
                        "name": "slug",
                        "code": "required",
                        "reason": _("This field is required."),
                    },
                ],
            },
        )

    def test_create_form_unsuccessful_without_authorization(self):
        url = reverse("api:form-list")
        data = {
            "name": "Test Post Form",
            "slug": "test-post-form",
        }
        response = self.client.post(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Form.objects.exists())

    def test_partial_update_of_form(self):
        form = FormFactory.create()
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "name": "Test Patch Form",
        }
        response = self.client.patch(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        form.refresh_from_db()
        self.assertEqual(form.name, "Test Patch Form")

    def test_partial_update_of_form_unsuccessful_without_authorization(self):
        form = FormFactory.create()
        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "name": "Test Patch Form",
        }
        response = self.client.patch(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        # as staff
        self.user.is_staff = True
        self.user.save()

        response = self.client.patch(url, data=data)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_partial_update_of_form_unsuccessful_when_form_cannot_be_found(self):
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": uuid.uuid4()})
        data = {
            "name": "Test Patch Form",
        }
        response = self.client.patch(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_complete_update_of_form_successful(self):
        form = FormFactory.create()
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "name": "Test Put Form",
            "slug": "test-put-form",
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        form.refresh_from_db()
        self.assertEqual(form.name, "Test Put Form")
        self.assertEqual(form.slug, "test-put-form")

    def test_maintenance_mode_value_returned_through_api(self):
        form = FormFactory.create()
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})

        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["maintenanceMode"], False)

    def test_global_config_text_field_values_returned_through_api(self):
        # set the defaults to compare
        config = GlobalConfiguration.get_solo()
        config.form_begin_text = "Begin form"
        config.form_previous_text = "Previous page"
        config.form_change_text = "Change"
        config.form_confirm_text = "Confirm"
        config.save()

        form = FormFactory.create()
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})

        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        literals_data = response.json()["literals"]
        self.assertEqual(literals_data["beginText"]["resolved"], "Begin form")
        self.assertEqual(literals_data["beginText"]["value"], "")
        self.assertEqual(literals_data["previousText"]["resolved"], "Previous page")
        self.assertEqual(literals_data["previousText"]["value"], "")
        self.assertEqual(literals_data["changeText"]["resolved"], "Change")
        self.assertEqual(literals_data["changeText"]["value"], "")
        self.assertEqual(literals_data["confirmText"]["resolved"], "Confirm")
        self.assertEqual(literals_data["confirmText"]["value"], "")

    def test_global_config_steps_text_field_values_returned_through_api(self):
        # set the defaults to compare
        config = GlobalConfiguration.get_solo()
        config.form_step_previous_text = "Previous page"
        config.form_step_save_text = "Save current information"
        config.form_step_next_text = "Next"
        config.save()

        form = FormFactory.create()
        FormStepFactory.create(form=form)
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})

        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        step_literals_data = response.json()["steps"][0]["literals"]
        self.assertEqual(
            step_literals_data["previousText"]["resolved"], "Previous page"
        )
        self.assertEqual(step_literals_data["previousText"]["value"], "")
        self.assertEqual(
            step_literals_data["saveText"]["resolved"], "Save current information"
        )
        self.assertEqual(step_literals_data["saveText"]["value"], "")
        self.assertEqual(step_literals_data["nextText"]["resolved"], "Next")
        self.assertEqual(step_literals_data["nextText"]["value"], "")

    def test_global_config_communication_preferences_portal_url_value_returned_through_api(
        self,
    ):
        config = GlobalConfiguration.get_solo()
        config.communication_preferences_portal_url = "https://example-portal-url.com"
        config.save()

        form = FormFactory.create()
        FormStepFactory.create(form=form)
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})

        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.json()["communicationPreferencesPortalUrl"],
            "https://example-portal-url.com",
        )

    def test_overridden_text_field_values_returned_through_api(self):
        form = FormFactory.create(
            begin_text="Overridden Begin Text",
            previous_text="Overridden Previous Text",
            change_text="Overridden Change Text",
            confirm_text="Overridden Confirm Text",
        )
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})

        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        literals_data = response.json()["literals"]
        self.assertEqual(
            literals_data["beginText"]["resolved"], "Overridden Begin Text"
        )
        self.assertEqual(literals_data["beginText"]["value"], "Overridden Begin Text")
        self.assertEqual(
            literals_data["previousText"]["resolved"], "Overridden Previous Text"
        )
        self.assertEqual(
            literals_data["previousText"]["value"], "Overridden Previous Text"
        )
        self.assertEqual(
            literals_data["changeText"]["resolved"], "Overridden Change Text"
        )
        self.assertEqual(literals_data["changeText"]["value"], "Overridden Change Text")
        self.assertEqual(
            literals_data["confirmText"]["resolved"], "Overridden Confirm Text"
        )
        self.assertEqual(
            literals_data["confirmText"]["value"], "Overridden Confirm Text"
        )

    def test_overridden_steps_text_field_values_returned_through_api(self):
        form = FormFactory.create()
        FormStepFactory.create(
            form=form,
            previous_text="Overridden Previous Text",
            save_text="Overridden Save Text",
            next_text="Overridden Next Text",
        )
        # self.client.logout()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})

        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        step_literals_data = response.json()["steps"][0]["literals"]
        self.assertEqual(
            step_literals_data["previousText"]["resolved"],
            "Overridden Previous Text",
        )
        self.assertEqual(
            step_literals_data["previousText"]["value"], "Overridden Previous Text"
        )
        self.assertEqual(
            step_literals_data["saveText"]["resolved"], "Overridden Save Text"
        )
        self.assertEqual(
            step_literals_data["saveText"]["value"], "Overridden Save Text"
        )
        self.assertEqual(
            step_literals_data["nextText"]["resolved"], "Overridden Next Text"
        )
        self.assertEqual(
            step_literals_data["nextText"]["value"], "Overridden Next Text"
        )

    def test_create_form_in_maintenance_mode_successful(self):
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()
        url = reverse("api:form-list")
        data = {
            "name": "Test Post Form",
            "slug": "test-post-form",
            "maintenanceMode": True,
        }
        response = self.client.post(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Form.objects.count(), 1)
        form = Form.objects.get()
        self.assertEqual(form.name, "Test Post Form")
        self.assertEqual(form.slug, "test-post-form")
        self.assertEqual(form.maintenance_mode, True)

    def test_create_form_with_custom_texts_successful(self):
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()
        url = reverse("api:form-list")
        data = {
            "name": "Test Post Form",
            "slug": "test-post-form",
            "literals": {
                "beginText": {"value": "Different Begin Text"},
                "previousText": {"value": "Different Previous Text"},
                "changeText": {"value": "Different Change Text"},
                "confirmText": {"value": "Different Confirm Text"},
            },
        }
        response = self.client.post(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Form.objects.count(), 1)
        form = Form.objects.get()
        self.assertEqual(form.name, "Test Post Form")
        self.assertEqual(form.slug, "test-post-form")
        self.assertEqual(form.begin_text, "Different Begin Text")
        self.assertEqual(form.previous_text, "Different Previous Text")
        self.assertEqual(form.change_text, "Different Change Text")
        self.assertEqual(form.confirm_text, "Different Confirm Text")

    def test_updating_of_form_to_put_it_in_maintenance_mode(self):
        form = FormFactory.create()
        self.user.is_staff = True
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "maintenanceMode": True,
        }
        response = self.client.patch(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        form.refresh_from_db()
        self.assertEqual(form.maintenance_mode, True)

    def test_updating_of_form_texts_successful(self):
        form = FormFactory.create()
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "literals": {
                "beginText": {"value": "Different Begin Text"},
                "previousText": {"value": "Different Previous Text"},
                "changeText": {"value": "Different Change Text"},
                "confirmText": {"value": "Different Confirm Text"},
            }
        }
        response = self.client.patch(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        form.refresh_from_db()
        self.assertEqual(form.begin_text, "Different Begin Text")
        self.assertEqual(form.previous_text, "Different Previous Text")
        self.assertEqual(form.change_text, "Different Change Text")
        self.assertEqual(form.confirm_text, "Different Confirm Text")

    def test_updating_of_single_form_text_successful(self):
        form = FormFactory.create()
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "literals": {
                "beginText": {"value": "Different Begin Text"},
            }
        }
        response = self.client.patch(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        form.refresh_from_db()
        self.assertEqual(form.begin_text, "Different Begin Text")

    @patch(
        "openforms.api.exception_handling.uuid.uuid4",
        return_value="95a55a81-d316-44e8-b090-0519dd21be5f",
    )
    def test_complete_update_of_form_with_incomplete_data_unsuccessful(self, _mock):
        form = FormFactory.create()
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "name": "Test Put Form",
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.json(),
            {
                "type": "http://testserver/fouten/ValidationError/",
                "code": "invalid",
                "title": _("Invalid input."),
                "status": 400,
                "detail": "",
                "instance": "urn:uuid:95a55a81-d316-44e8-b090-0519dd21be5f",
                "invalidParams": [
                    {
                        "name": "slug",
                        "code": "required",
                        "reason": _("This field is required."),
                    }
                ],
            },
        )

    def test_complete_update_of_form_unsuccessful_without_authorization(self):
        form = FormFactory.create()
        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "name": "Test Post Form",
            "slug": "test-post-form",
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        form.refresh_from_db()
        self.assertNotEqual(form.name, "Test Put Form")
        self.assertNotEqual(form.slug, "test-put-form")

    @patch(
        "openforms.api.exception_handling.uuid.uuid4",
        return_value="95a55a81-d316-44e8-b090-0519dd21be5f",
    )
    def test_complete_update_of_form_unsuccessful_with_bad_data(self, _mock):
        form = FormFactory.create()
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()
        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "bad": "data",
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.json(),
            {
                "type": "http://testserver/fouten/ValidationError/",
                "code": "invalid",
                "title": _("Invalid input."),
                "status": 400,
                "detail": "",
                "instance": "urn:uuid:95a55a81-d316-44e8-b090-0519dd21be5f",
                "invalidParams": [
                    {
                        "name": "name",
                        "code": "required",
                        "reason": _("This field is required."),
                    },
                    {
                        "name": "slug",
                        "code": "required",
                        "reason": _("This field is required."),
                    },
                ],
            },
        )

    def test_complete_update_of_form_when_form_cannot_be_found(self):
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": uuid.uuid4()})
        data = {
            "name": "Test Post Form",
            "slug": "test-post-form",
        }
        response = self.client.put(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_create_form_with_confirmation_email_template_successful(self):
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()
        url = reverse("api:form-list")
        data = {
            "name": "Test Post Form",
            "slug": "test-post-form",
            "confirmation_email_template": {
                "subject": "The subject",
                "content": "The content: {% appointment_information %} {% payment_information %} {% cosign_information %}",
            },
        }
        response = self.client.post(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Form.objects.count(), 1)
        form = Form.objects.get()
        self.assertEqual(form.name, "Test Post Form")
        self.assertEqual(form.slug, "test-post-form")
        self.assertEqual(form.confirmation_email_template.subject, "The subject")
        self.assertEqual(
            form.confirmation_email_template.content,
            "The content: {% appointment_information %} {% payment_information %} {% cosign_information %}",
        )

    def test_creating_a_confirmation_email_template_for_an_existing_form(self):
        form = FormFactory.create()
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "confirmation_email_template": {
                "subject": "The subject",
                "content": "The content {% appointment_information %} {% payment_information %} {% cosign_information %}",
            }
        }
        response = self.client.patch(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        form.refresh_from_db()
        self.assertEqual(form.confirmation_email_template.subject, "The subject")
        self.assertEqual(
            form.confirmation_email_template.content,
            "The content {% appointment_information %} {% payment_information %} {% cosign_information %}",
        )

    def test_creating_a_confirmation_email_fails_for_missing_template_tags(self):
        form = FormFactory.create()
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "confirmation_email_template": {
                "subject": "The subject",
                "content": "The content {% appointment_information %} {% payment_information %} {% cosign_information %}",
            }
        }

        for missing_tag in [
            "{% appointment_information %}",
            "{% payment_information %}",
        ]:
            with self.subTest(missing_tag=missing_tag):
                modified_data = copy.deepcopy(data)
                modified_data["confirmation_email_template"]["content"] = modified_data[
                    "confirmation_email_template"
                ]["content"].replace(missing_tag, "")

                response = self.client.patch(url, data=modified_data)

                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(
                    response.json()["invalidParams"][0]["reason"],
                    _("Missing required template-tag {tag}").format(tag=missing_tag),
                )

    def test_updating_a_confirmation_email_template(self):
        form = FormFactory.create()
        ConfirmationEmailTemplateFactory.create(
            form=form,
            subject="Initial subject",
            content="Initial content",
        )
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "confirmation_email_template": {
                "subject": "Updated subject",
                "content": "Updated content: {% appointment_information %} {% payment_information %} {% cosign_information %}",
            }
        }
        response = self.client.patch(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        form.refresh_from_db()
        self.assertEqual(form.confirmation_email_template.subject, "Updated subject")
        self.assertEqual(
            form.confirmation_email_template.content,
            "Updated content: {% appointment_information %} {% payment_information %} {% cosign_information %}",
        )

    def test_deleting_a_confirmation_email_template_through_the_api(self):
        form = FormFactory.create()
        ConfirmationEmailTemplateFactory.create(
            form=form,
            subject="Initial subject",
            content="Initial content",
        )
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "confirmation_email_template": None,
        }

        response = self.client.patch(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        form.refresh_from_db()

        self.assertEqual(form.confirmation_email_template.content, "")
        self.assertEqual(form.confirmation_email_template.subject, "")

    def test_sending_empty_confirmation_email_template_removes_the_confirmation_email_template(
        self,
    ):
        form = FormFactory.create()
        ConfirmationEmailTemplateFactory.create(
            form=form,
            subject="Initial subject",
            content="Initial content",
        )
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {"confirmation_email_template": {"subject": "", "content": ""}}

        response = self.client.patch(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        form.refresh_from_db()

        self.assertEqual(form.confirmation_email_template.content, "")
        self.assertEqual(form.confirmation_email_template.subject, "")

    def test_getting_a_form_with_a_confirmation_email_template(self):
        form = FormFactory.create()
        ConfirmationEmailTemplateFactory.create(
            form=form,
            subject="Initial subject",
            content="Initial content",
        )
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.json()["confirmationEmailTemplate"],
            {
                "subject": "Initial subject",
                "content": "Initial content",
                "cosignContent": "",
                "cosignSubject": "",
                "translations": {
                    "en": {
                        "content": "",
                        "subject": "",
                        "cosignContent": "",
                        "cosignSubject": "",
                    },
                    "nl": {
                        "content": "Initial content",
                        "subject": "Initial subject",
                        "cosignContent": "",
                        "cosignSubject": "",
                    },
                },
            },
        )

    def test_submission_confirmation_template_invalid_template(self):
        """
        Test 1064 regression: invalid template code was accepted.
        """
        form = FormFactory.create()
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()
        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})

        data = {
            "submission_confirmation_template": "yo {% invalid_tag %}",
        }

        response = self.client.patch(url, data)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        error = response.json()["invalidParams"][0]
        self.assertEqual(error["name"], "submissionConfirmationTemplate")
        self.assertEqual(error["code"], "syntax_error")

    def test_create_form_with_brp_personen_request_options_successful(self):
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()
        url = reverse("api:form-list")
        data = {
            "name": "Test Post Form",
            "slug": "test-post-form",
            "brp_personen_request_options": {
                "brp_personen_purpose_limitation_header_value": "BRPACT-AanschrijvenZakelijkGerechtigde",
                "brp_personen_processing_header_value": "Financiële administratie@Correspondentie factuur",
            },
        }
        response = self.client.post(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Form.objects.count(), 1)
        form = Form.objects.get()
        self.assertEqual(form.name, "Test Post Form")
        self.assertEqual(form.slug, "test-post-form")
        self.assertEqual(
            form.brp_personen_request_options.brp_personen_purpose_limitation_header_value,
            "BRPACT-AanschrijvenZakelijkGerechtigde",
        )
        self.assertEqual(
            form.brp_personen_request_options.brp_personen_processing_header_value,
            "Financiële administratie@Correspondentie factuur",
        )

    def test_creating_a_brp_personen_request_options_for_an_existing_form(self):
        form = FormFactory.create()
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "name": "Test Post Form",
            "slug": "test-post-form",
            "brp_personen_request_options": {
                "brp_personen_purpose_limitation_header_value": "BRPACT-AanschrijvenZakelijkGerechtigde",
                "brp_personen_processing_header_value": "Financiële administratie@Correspondentie factuur",
            },
        }
        response = self.client.patch(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        form.refresh_from_db()
        self.assertEqual(
            form.brp_personen_request_options.brp_personen_purpose_limitation_header_value,
            "BRPACT-AanschrijvenZakelijkGerechtigde",
        )
        self.assertEqual(
            form.brp_personen_request_options.brp_personen_processing_header_value,
            "Financiële administratie@Correspondentie factuur",
        )

    def test_create_form_auto_login_authentication_backend_validation_fails(self):
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-list")
        data = {
            "name": "Test Put Form",
            "slug": "test-put-form",
            "auth_backends": [
                {
                    "backend": "digid",
                }
            ],
            "auto_login_authentication_backend": "eherkenning",
        }

        response = self.client.post(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        error = response.json()["invalidParams"][0]

        self.assertEqual(error["name"], "autoLoginAuthenticationBackend")
        self.assertEqual(error["code"], "invalid")

    def test_update_form_auto_login_authentication_backend_validation_fails(self):
        form = FormFactory.create()
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "name": "Test Put Form",
            "slug": "test-put-form",
            "auth_backends": [
                {
                    "backend": "digid",
                }
            ],
            "auto_login_authentication_backend": "eherkenning",
        }

        for verb in ["put", "patch"]:
            with self.subTest(verb=verb):
                response = getattr(self.client, verb)(url, data=data)

                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

                error = response.json()["invalidParams"][0]

                self.assertEqual(error["name"], "autoLoginAuthenticationBackend")
                self.assertEqual(error["code"], "invalid")

    def test_partial_update_form_auto_login_authentication_backend_validation_fails(
        self,
    ):
        """
        When altering `auth_backends` on an existing form that has a
        `auto_login_authentication_backend` configured, validation should check whether
        this auto login backend is still allowed
        """
        form = FormFactory.create(
            authentication_backend="digid", auto_login_authentication_backend="digid"
        )
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "auth_backends": [
                {
                    "backend": "eherkenning",
                }
            ],
        }

        response = self.client.patch(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        error = response.json()["invalidParams"][0]

        self.assertEqual(error["name"], "autoLoginAuthenticationBackend")
        self.assertEqual(error["code"], "invalid")

    def test_create_form_auto_login_authentication_backend_validation_succeeds(self):
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-list")
        data = {
            "name": "Test Put Form",
            "slug": "test-put-form",
            "auth_backends": [
                {
                    "backend": "eherkenning",
                },
                {
                    "backend": "digid",
                },
            ],
            "auto_login_authentication_backend": "digid",
        }

        response = self.client.post(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_update_form_auto_login_authentication_backend_validation_succeeds(self):
        form = FormFactory.create()
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "name": "Test Put Form",
            "slug": "test-put-form",
            "auth_backends": [
                {
                    "backend": "eherkenning",
                },
                {
                    "backend": "digid",
                },
            ],
            "auto_login_authentication_backend": "digid",
        }

        for verb in ["put", "patch"]:
            with self.subTest(verb=verb):
                response = getattr(self.client, verb)(url, data=data)

                self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_create_form_with_valid_authentication_backend_loa_choice_succeeds(self):
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-list")
        data = {
            "name": "Test Form",
            "slug": "test-form",
            "auth_backends": [
                {
                    "backend": "digid",
                    "options": {
                        "loa": DigiDAssuranceLevels.middle,
                    },
                }
            ],
        }

        response = self.client.post(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        data = response.json()["authBackends"][0]

        self.assertEqual(data["backend"], "digid")
        self.assertEqual(data["options"], {"loa": DigiDAssuranceLevels.middle})

    def test_create_form_with_invalid_authentication_backend_loa_choice_fails(self):
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-list")
        data = {
            "name": "Test Form",
            "slug": "test-form",
            "auth_backends": [
                {
                    "backend": "digid",
                    "options": {
                        "loa": "whatever",
                    },
                }
            ],
        }

        response = self.client.post(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        error = response.json()["invalidParams"][0]

        self.assertEqual(error["name"], "authBackends.0.options.loa")
        self.assertEqual(error["code"], "invalid_choice")

    def test_create_form_with_unknown_authentication_backend_attribute_succeeds_with_only_allowed_attributes(
        self,
    ):
        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-list")
        data = {
            "name": "Test Form",
            "slug": "test-form",
            "auth_backends": [
                {
                    "backend": "digid",
                    "options": {
                        "loa": DigiDAssuranceLevels.middle,
                        "some_unknown_attribute": "should be removed",
                    },
                }
            ],
        }

        response = self.client.post(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        data = response.json()["authBackends"][0]

        self.assertEqual(data["backend"], "digid")
        self.assertEqual(data["options"], {"loa": DigiDAssuranceLevels.middle})

    def test_appointment_type_can_be_assigned_when_plugin_configured(self):
        config = AppointmentsConfig.get_solo()
        config.plugin = "demo"
        config.save()

        self.addCleanup(AppointmentsConfig.clear_cache)

        form = FormFactory.create(type=FormTypeChoices.regular)

        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "name": form.name,
            "slug": form.slug,
            "type": FormTypeChoices.appointment,
        }

        response = self.client.put(url, data=data)
        form.refresh_from_db()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(form.type, FormTypeChoices.appointment)

    def test_appointment_type_cant_be_assigned_when_plugin_not_configured(self):
        AppointmentsConfig.clear_cache()
        form = FormFactory.create(type=FormTypeChoices.regular)

        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "name": form.name,
            "slug": form.slug,
            "type": FormTypeChoices.appointment,
        }

        response = self.client.put(url, data=data)
        errors = response.data["invalid_params"][0]
        form.refresh_from_db()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(form.type, FormTypeChoices.regular)
        self.assertEqual(
            errors["reason"],
            _("Appointment forms require an appointment plugin to be configured."),
        )

    @patch("csp_post_processor.processor.get_html_id")
    @tag("gh-5730", "gh-6113")
    def test_table_markup_in_explanation_template_not_mangled(self, mock_get_html_id):
        self.maxDiff = None
        mock_get_html_id.side_effect = ("1", "2", "3", "4")
        form = FormFactory.create(
            # HTML input taken from database after adding a table with TinyMCE
            explanation_template="""
                <table style="border-collapse: collapse; width: 100%;" border="1">
                    <colgroup>
                        <col style="width: 25%;">
                        <col style="width: 75%;">
                    </colgroup>
                    <tbody>
                        <tr>
                            <td>Tab</td>
                            <td style="border-style: none;">El</td>
                        </tr>
                    </tbody>
                </table>
            """,
            generate_minimal_setup=True,
        )
        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})

        response = self.client.get(url, headers={"X-CSP-Nonce": "dGVzdA=="})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertHTMLEqual(
            response.json()["explanationTemplate"],
            """
            <style nonce="dGVzdA==">
                #nonce-5fa62ae6176f3746142503a6ebe96cb3-1 { border-collapse: collapse;width: 100%; }
                #nonce-5fa62ae6176f3746142503a6ebe96cb3-2 { width: 25%; }
                #nonce-5fa62ae6176f3746142503a6ebe96cb3-3 { width: 75%; }
                #nonce-5fa62ae6176f3746142503a6ebe96cb3-4 { border-style: none; }
            </style>
            <table id="nonce-5fa62ae6176f3746142503a6ebe96cb3-1">
                <colgroup>
                    <col id="nonce-5fa62ae6176f3746142503a6ebe96cb3-2">
                    <col id="nonce-5fa62ae6176f3746142503a6ebe96cb3-3">
                </colgroup>
                <tbody>
                    <tr>
                        <td>Tab</td>
                        <td id="nonce-5fa62ae6176f3746142503a6ebe96cb3-4">El</td>
                    </tr>
                </tbody>
            </table>
            """,
        )

    def test_get_help_callout_page(self):
        form = FormFactory.create(help_callout_page_display="before_start_page")

        config = GlobalConfiguration.get_solo()
        config.help_callout_page_content = """
            <p>Some content</p>
            <a onclick="evil();">text</a>
        """
        config.help_callout_page_image = SimpleUploadedFile(
            "some_image.png", b"Some bytes", content_type="image/png"
        )
        config.save()

        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        response_data = self.client.get(
            url, headers={NONCE_HTTP_HEADER: "some nonce"}
        ).json()

        expected_content = """
        <p>Some content</p>
        <a>text</a>
        """

        self.assertEqual(
            "before_start_page", response_data["helpCalloutPage"]["display"]
        )
        self.assertHTMLEqual(
            expected_content, response_data["helpCalloutPage"]["content"]
        )
        self.assertTrue(
            response_data["helpCalloutPage"]["image"].startswith(
                "http://testserver/media/help-callout-page/some_image",
            )
        )

    def test_put_help_callout_page(self):
        form = FormFactory.create(name="Test", slug="test")

        self.user.user_permissions.add(Permission.objects.get(codename="change_form"))
        self.user.is_staff = True
        self.user.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})

        with self.subTest("happy flow"):
            data = {
                "name": "Test",
                "slug": "test",
                "helpCalloutPage": {"display": "before_start_page"},
            }

            response = self.client.put(url, data=data)
            self.assertEqual(status.HTTP_200_OK, response.status_code)
            form.refresh_from_db()
            self.assertEqual("before_start_page", form.help_callout_page_display)

        with self.subTest("non-existing choice"):
            data = {
                "name": "Test",
                "slug": "test",
                "helpCalloutPage": {"display": "non_existing_choice"},
            }

            response = self.client.put(url, data=data)
            self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)


class HelpDialogFormsAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.user = UserFactory.create(is_staff=True, is_superuser=True)

    def setUp(self):
        super().setUp()

        self.client.force_authenticate(user=self.user)

    def _schedule_cleanup(self, form: Form):
        if not form.help_dialog_image.name:
            return

        self.addCleanup(
            lambda: form.help_dialog_image.storage.delete(form.help_dialog_image.name)
        )

    def test_retrieve_form_with_help_dialog_configured(self):
        form = FormFactory.create(
            help_dialog_content="Content with <strong>minimal</strong> tags.",
            help_dialog_image=ContentFile(content=PIXEL_PNG, name="pixel.png"),
        )
        self._schedule_cleanup(form)
        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})

        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        help_dialog = response.json()["helpDialog"]
        self.assertIsInstance(help_dialog, dict)
        self.assertEqual(
            help_dialog["content"], "Content with <strong>minimal</strong> tags."
        )
        self.assertEqual(
            help_dialog["image"],
            f"http://testserver{form.help_dialog_image.url}",
        )

    def test_create_form_with_only_help_dialog_content_and_no_image(self):
        url = reverse("api:form-list")
        # minimal data
        data = {
            "name": "Test Post Form",
            "slug": "test-post-form",
            "helpDialog": {
                "content": "-ignore me-",
                "image": "",
            },
            "translations": {
                "nl": {"helpDialogContent": "Hallo daar"},
                "en": {"helpDialogContent": "Hello there"},
            },
        }

        response = self.client.post(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        form = Form.objects.get()
        self._schedule_cleanup(form)

        self.assertEqual(form.help_dialog_image, "")
        self.assertEqual(form.help_dialog_content, "Hallo daar")
        self.assertEqual(form.help_dialog_content_en, "Hello there")

    def test_create_form_with_help_dialog_content_and_image(self):
        url = reverse("api:form-list")
        # minimal data
        data = {
            "name": "Test Post Form",
            "slug": "test-post-form",
            "helpDialog": {
                "content": "Hello there",
                "image": base64.b64encode(PIXEL_PNG).decode("ascii"),
            },
        }

        response = self.client.post(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        form = Form.objects.get()
        self._schedule_cleanup(form)
        self.assertNotEqual(form.help_dialog_image, "")
        name = form.help_dialog_image.name
        self.assertTrue(name.endswith(".png"))
        self.assertTrue(form.help_dialog_image.storage.exists(name))


class FormsAPITranslationTests(APITestCase):
    maxDiff = None

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        with translation.override("en"):
            cls.en_form = FormFactory.create(
                name="Form 1",
                begin_text="start",
                previous_text="prev",
                change_text="change",
                confirm_text="confirm",
            )
            ConfirmationEmailTemplateFactory.create(
                form=cls.en_form,
                subject="Initial subject",
                content="Initial content",
            )
            FormStepFactory.create(
                form=cls.en_form,
                next_text="Next",
                previous_text="Previous",
                save_text="Save",
            )

        cls.user = StaffUserFactory.create(user_permissions=["change_form"])

    def setUp(self):
        super().setUp()

        self.addCleanup(GlobalConfiguration.clear_cache)

    def test_detail_shows_translated_values_based_on_request_header(self):
        with translation.override("en"):
            form = FormFactory.create(
                translation_enabled=True,
                begin_text="start",
                previous_text="prev",
                change_text="change",
                confirm_text="confirm",
                help_dialog_content="help dialog",
            )

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})

        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="en")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.headers["Content-Language"], "en")
        data = response.json()

        self.assertTrue(data["name"])  # it has a name from the factory

        def literal_value(field):
            return data["literals"][field]["value"]

        self.assertEqual(literal_value("beginText"), "start")
        self.assertEqual(literal_value("previousText"), "prev")
        self.assertEqual(literal_value("changeText"), "change")
        self.assertEqual(literal_value("confirmText"), "confirm")

        self.assertEqual(data["helpDialog"]["content"], "help dialog")

    @patch(
        "openforms.forms.models.utils.GlobalConfiguration.get_solo",
        return_value=GlobalConfiguration(
            form_begin_text_en="Begin form",
            form_begin_text_nl="Dutch",
            form_previous_text_en="English",
            form_previous_text_nl="Dutch",
        ),
    )
    def test_detail_shows_translated_literals_use_global_defaults(self, *m):
        en_nl_combos = (
            ("", "Start formulier"),
            ("", ""),
            ("", None),
            (None, ""),
            (None, "Start formulier"),
        )

        for en, nl in en_nl_combos:
            with self.subTest(begin_text_en=en, begin_text_nl=nl):
                form = FormFactory.create(
                    translation_enabled=True,
                    begin_text_en=en,
                    begin_text_nl=nl,  # should always be ignored
                    previous_text_en="",
                    previous_text_nl="",
                    change_text="",
                    confirm_text="",
                )

                url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})

                response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="en")

                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual(response.headers["Content-Language"], "en")
                data = response.json()

                self.assertTrue(data["name"])  # it has a name from the factory

                self.assertEqual(
                    data["literals"]["beginText"]["resolved"], "Begin form"
                )
                self.assertEqual(
                    data["literals"]["previousText"]["resolved"], "English"
                )

    def test_detail_shows_translated_values_based_on_cookie(self):
        # request the api for Dutch, with a browser that negotiates English
        lang_url = reverse("api:i18n:language")
        response = self.client.put(
            lang_url, data={"code": "nl"}, HTTP_ACCEPT_LANGUAGE="en"
        )

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": self.en_form.uuid})
        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="en")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.headers["Content-Language"], "nl")
        form = response.json()

        # The form is only translated into English
        # assert all values of this Dutch one are empty
        self.assertTrue(
            all(literal["value"] == "" for literal in form["literals"].values())
        )

    def test_activate_default_language_translation_enabled_false(self):
        """
        Default language should be set, because translation is disabled (ignoring any language headers)
        """
        form = FormFactory.create(translation_enabled=False)
        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})

        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="en")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Language"], "nl")
        self.assertIn(settings.LANGUAGE_COOKIE_NAME, response.cookies)

        language_cookie = response.cookies[settings.LANGUAGE_COOKIE_NAME]

        self.assertEqual(language_cookie.key, settings.LANGUAGE_COOKIE_NAME)
        self.assertEqual(language_cookie.value, "nl")
        self.assertEqual(language_cookie["expires"], "")
        self.assertEqual(language_cookie["path"], "/")
        self.assertEqual(language_cookie["comment"], "")
        self.assertEqual(language_cookie["domain"], "")
        self.assertEqual(language_cookie["max-age"], "")
        self.assertEqual(language_cookie["httponly"], True)
        self.assertEqual(language_cookie["version"], "")
        self.assertEqual(language_cookie["samesite"], settings.LANGUAGE_COOKIE_SAMESITE)
        self.assertEqual(translation.get_language(), settings.LANGUAGE_CODE)

    def test_activate_default_language_translation_enabled_true(self):
        """
        Endpoint should do nothing in this case, because translation is enabled
        """
        form = FormFactory.create(translation_enabled=True)
        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})

        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="en")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Language"], "en")
        self.assertNotIn(settings.LANGUAGE_COOKIE_NAME, response.cookies)
        self.assertEqual(translation.get_language(), "en")

    def test_detail_staff_show_translations(self):
        """
        Translations for all available languages should be returned for staff users, because they are relevant for the form design UI
        """
        self.user = UserFactory.create(is_staff=True)
        self.client.force_authenticate(user=self.user)

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": self.en_form.uuid})
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["translations"],
            {
                "en": {
                    "begin_text": "start",
                    "change_text": "change",
                    "confirm_text": "confirm",
                    "introduction_page_content": "",
                    "explanation_template": "",
                    "name": "Form 1",
                    "previous_text": "prev",
                    "submission_confirmation_template": "",
                    "help_dialog_content": "",
                },
                "nl": {
                    "begin_text": "",
                    "change_text": "",
                    "confirm_text": "",
                    "introduction_page_content": "",
                    "explanation_template": "",
                    "name": "",
                    "previous_text": "",
                    "submission_confirmation_template": "",
                    "help_dialog_content": "",
                },
            },
        )
        self.assertEqual(
            response.data["confirmation_email_template"]["translations"],
            {
                "en": {
                    "subject": "Initial subject",
                    "content": "Initial content",
                    "cosign_content": "",
                    "cosign_subject": "",
                },
                "nl": {
                    "subject": "",
                    "content": "",
                    "cosign_content": "",
                    "cosign_subject": "",
                },
            },
        )

    def test_detail_non_staff_no_translations(self):
        """
        Translations for different languages than the active language should not be returned for non-staff users
        """
        url = reverse("api:form-detail", kwargs={"uuid_or_slug": self.en_form.uuid})
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn("translations", response.data)
        self.assertNotIn("translations", response.data["steps"][0]["literals"])

    def test_create_with_translations(self):
        self.client.force_authenticate(user=self.user)

        url = reverse("api:form-list")
        data = {
            "name": "Test Post Form",
            "slug": "test-post-form",
            "auth_backends": [
                {
                    "backend": "digid",
                }
            ],
            "translations": {
                "en": {
                    "name": "Form 1",
                    "begin_text": "start",
                    "change_text": "change",
                    "confirm_text": "confirm",
                    "previous_text": "prev",
                    "explanation_template": "explanation",
                    "submission_confirmation_template": "submission",
                    "help_dialog_content": "help information",
                },
                "nl": {
                    "name": "Formulier 1",
                    "begin_text": "begin",
                    "change_text": "pas aan",
                    "confirm_text": "bevestig",
                    "previous_text": "vorige",
                    "explanation_template": "uitleg",
                    "submission_confirmation_template": "bevestiging",
                    "help_dialog_content": "hulpinformatie",
                },
            },
            "confirmation_email_template": {
                "subject": "foo",
                "content": "{% appointment_information %} {% payment_information %} {% cosign_information %}",
                "translations": {
                    "en": {
                        "subject": "Subject",
                        "content": "Content {% appointment_information %} {% payment_information %} {% cosign_information %}",
                    },
                    "nl": {
                        "subject": "Onderwerp",
                        "content": "Inhoud {% appointment_information %} {% payment_information %} {% cosign_information %}",
                    },
                },
            },
        }

        response = self.client.post(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        form = Form.objects.get(uuid=response.data["uuid"])

        self.assertEqual(form.begin_text_en, "start")
        self.assertEqual(form.change_text_en, "change")
        self.assertEqual(form.confirm_text_en, "confirm")
        self.assertEqual(form.explanation_template_en, "explanation")
        self.assertEqual(form.name_en, "Form 1")
        self.assertEqual(form.previous_text_en, "prev")
        self.assertEqual(form.submission_confirmation_template_en, "submission")
        self.assertEqual(form.help_dialog_content_en, "help information")

        self.assertEqual(form.begin_text_nl, "begin")
        self.assertEqual(form.change_text_nl, "pas aan")
        self.assertEqual(form.confirm_text_nl, "bevestig")
        self.assertEqual(form.explanation_template_nl, "uitleg")
        self.assertEqual(form.name_nl, "Formulier 1")
        self.assertEqual(form.previous_text_nl, "vorige")
        self.assertEqual(form.submission_confirmation_template_nl, "bevestiging")
        self.assertEqual(form.help_dialog_content_nl, "hulpinformatie")

        self.assertEqual(form.confirmation_email_template.subject_en, "Subject")
        self.assertEqual(
            form.confirmation_email_template.content_en,
            "Content {% appointment_information %} {% payment_information %} {% cosign_information %}",
        )

        self.assertEqual(form.confirmation_email_template.subject_nl, "Onderwerp")
        self.assertEqual(
            form.confirmation_email_template.content_nl,
            "Inhoud {% appointment_information %} {% payment_information %} {% cosign_information %}",
        )

    def test_update_with_translations(self):
        self.client.force_authenticate(user=self.user)

        form = FormFactory.create()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "translations": {
                "en": {
                    "begin_text": "start",
                    "change_text": "change",
                    "confirm_text": "confirm",
                    "name": "Form 1",
                    "previous_text": "prev",
                    "help_dialog_content": "help information",
                },
                "nl": {
                    "begin_text": "begin",
                    "change_text": "pas aan",
                    "confirm_text": "bevestig",
                    "name": "Formulier 1",
                    "previous_text": "vorige",
                    "help_dialog_content": "hulpinformatie",
                },
            },
            "confirmation_email_template": {
                "subject": "foo",
                "content": "{% appointment_information %} {% payment_information %} {% cosign_information %}",
                "translations": {
                    "en": {
                        "subject": "Subject",
                        "content": "Content {% appointment_information %} {% payment_information %} {% cosign_information %}",
                    },
                    "nl": {
                        "subject": "Onderwerp",
                        "content": "Inhoud {% appointment_information %} {% payment_information %} {% cosign_information %}",
                    },
                },
            },
        }
        response = self.client.patch(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        form.refresh_from_db()

        self.assertEqual(form.begin_text_en, "start")
        self.assertEqual(form.change_text_en, "change")
        self.assertEqual(form.confirm_text_en, "confirm")
        self.assertEqual(form.explanation_template_en, "")
        self.assertEqual(form.name_en, "Form 1")
        self.assertEqual(form.previous_text_en, "prev")
        self.assertEqual(form.submission_confirmation_template_en, "")
        self.assertEqual(form.help_dialog_content_en, "help information")

        self.assertEqual(form.begin_text_nl, "begin")
        self.assertEqual(form.change_text_nl, "pas aan")
        self.assertEqual(form.confirm_text_nl, "bevestig")
        self.assertEqual(form.explanation_template_nl, "")
        self.assertEqual(form.name_nl, "Formulier 1")
        self.assertEqual(form.previous_text_nl, "vorige")
        self.assertEqual(form.submission_confirmation_template_nl, "")
        self.assertEqual(form.help_dialog_content_nl, "hulpinformatie")

        self.assertEqual(form.confirmation_email_template.subject_en, "Subject")
        self.assertEqual(
            form.confirmation_email_template.content_en,
            "Content {% appointment_information %} {% payment_information %} {% cosign_information %}",
        )

        self.assertEqual(form.confirmation_email_template.subject_nl, "Onderwerp")
        self.assertEqual(
            form.confirmation_email_template.content_nl,
            "Inhoud {% appointment_information %} {% payment_information %} {% cosign_information %}",
        )

    def test_update_with_translations_confirmation_email_template_validate_content(
        self,
    ):
        self.client.force_authenticate(user=self.user)

        form = FormFactory.create()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
            "confirmation_email_template": {
                "subject": "foo",
                "content": "{% appointment_information %} {% payment_information %} {% cosign_information %}",
                "translations": {
                    "en": {
                        "subject": "Subject",
                        "content": "Content",
                    },
                    "nl": {
                        "subject": "Onderwerp",
                        "content": "Inhoud {% appointment_information %} {% payment_information %} {% cosign_information %}",
                    },
                },
            },
        }
        response = self.client.patch(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        invalid_params = response.json()["invalidParams"]
        self.assertEqual(
            invalid_params,
            [
                {
                    "name": "confirmationEmailTemplate.translations.en.content",
                    "code": "invalid",
                    "reason": _("Missing required template-tag {tag}").format(
                        tag="{% appointment_information %}, {% payment_information %}"
                    ),
                }
            ],
        )

    def test_update_with_translations_validate_literals(self):
        self.client.force_authenticate(user=self.user)

        form = FormFactory.create()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})
        data = {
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
        response = self.client.patch(url, data=data)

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

    def test_create_with_translations_normalize_values(self):
        self.client.force_authenticate(user=self.user)

        url = reverse("api:form-list")
        data = {
            "name": "Test Post Form",
            "slug": "test-post-form",
            "auth_backends": [
                {
                    "backend": "digid",
                }
            ],
            "translations": {
                "en": {
                    "begin_text": "start",
                    "change_text": "change",
                    "confirm_text": "confirm",
                },
                "nl": {
                    "explanation_template": "uitleg",
                    "name": "Formulier 1",
                    "previous_text": "vorige",
                    "submission_confirmation_template": "bevestiging",
                },
            },
            "confirmation_email_template": {
                "subject": "foo",
                "content": "{% appointment_information %} {% payment_information %} {% cosign_information %}",
                "translations": {
                    "en": {
                        "subject": "Subject",
                        "content": "Content {% appointment_information %} {% payment_information %} {% cosign_information %}",
                    },
                },
            },
        }

        response = self.client.post(url, data=data)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        form = Form.objects.get(uuid=response.data["uuid"])

        self.assertEqual(form.begin_text_en, "start")
        self.assertEqual(form.change_text_en, "change")
        self.assertEqual(form.confirm_text_en, "confirm")
        self.assertEqual(form.explanation_template_en, "")
        self.assertEqual(form.name_en, "")
        self.assertEqual(form.previous_text_en, "")
        self.assertEqual(form.submission_confirmation_template_en, "")

        self.assertEqual(form.begin_text_nl, "")
        self.assertEqual(form.change_text_nl, "")
        self.assertEqual(form.confirm_text_nl, "")
        self.assertEqual(form.explanation_template_nl, "uitleg")
        self.assertEqual(form.name_nl, "Formulier 1")
        self.assertEqual(form.previous_text_nl, "vorige")
        self.assertEqual(form.submission_confirmation_template_nl, "bevestiging")

        self.assertEqual(form.confirmation_email_template.subject_en, "Subject")
        self.assertEqual(
            form.confirmation_email_template.content_en,
            "Content {% appointment_information %} {% payment_information %} {% cosign_information %}",
        )

        # checks that the fallback to original non-translation fields is registered
        # in the default language field
        self.assertEqual(form.confirmation_email_template.subject_nl, "foo")
        self.assertEqual(
            form.confirmation_email_template.content_nl,
            "{% appointment_information %} {% payment_information %} {% cosign_information %}",
        )

    def test_help_callout_page_content(self):
        form = FormFactory.create(translation_enabled=True)

        config = GlobalConfiguration.get_solo()
        config.help_callout_page_content_nl = "Nederlands"
        config.help_callout_page_content_en = "English"
        config.save()

        url = reverse("api:form-detail", kwargs={"uuid_or_slug": form.uuid})

        for language, expected in (("nl", "Nederlands"), ("en", "English")):
            with self.subTest(language=language):
                response = self.client.get(url, headers={"Accept-Language": language})

                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual(response.headers["Content-Language"], language)
                data = response.json()
                self.assertEqual(expected, data["helpCalloutPage"]["content"])


class FormsProductDetailsAPITests(OFVCRMixin, HypothesisTestCase, APITestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.opt_service = OpenProductServiceFactory.create(for_test_docker_compose=True)
        cls.product_config = ProductConfiguration.get_solo()
        cls.product_config.open_product_service = cls.opt_service
        cls.product_config.save()

    def setUp(self):
        super().setUp()

        self.addCleanup(cache.clear)
        self.addCleanup(ProductConfiguration.clear_cache)

    def test_unauthorized_user_has_access(self):
        product = ProductFactory.create(is_open_product=True)
        form = FormFactory.create(product=product)

        response = self.client.get(
            reverse("api:form-product-details", kwargs={"uuid_or_slug": form.uuid})
        )

        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response_data["name"], "open product")
        self.assertEqual(
            response_data["content"],
            "<p>Lorem ipsum dolor sit amet, consectetur adipiscing elit. Vestibulum "
            "porttitor pulvinar magna, at maximus diam maximus ut. Pellentesque "
            "facilisis bibendum felis et mollis. Mauris at augue ligula. Mauris viverra "
            "tempor eros, eu consequat risus lobortis scelerisque. Nam et luctus sapien. "
            "Vestibulum feugiat vestibulum arcu, a eleifend purus pharetra et. Sed "
            "scelerisque volutpat molestie. Mauris dapibus ex vel turpis condimentum, "
            "non rhoncus nulla hendrerit. Mauris ipsum odio, dapibus quis rutrum nec, "
            "sollicitudin ac sapien. Praesent gravida est ipsum, a commodo risus "
            "vulputate eu. Quisque sollicitudin ex in leo fermentum aliquet.</p>\n\n\n"
            "<p>Lorem ipsum dolor sit amet, consectetur adipiscing elit. Vestibulum "
            "porttitor pulvinar magna, at maximus diam maximus ut. Pellentesque facilisis "
            "bibendum felis et mollis. Mauris at augue ligula. Mauris viverra tempor "
            "eros, eu consequat risus lobortis scelerisque. Nam et luctus sapien. "
            "Vestibulum feugiat vestibulum arcu, a eleifend purus pharetra et. Sed "
            "scelerisque volutpat molestie. Mauris dapibus ex vel turpis condimentum, "
            "non rhoncus nulla hendrerit. Mauris ipsum odio, dapibus quis rutrum nec, "
            "sollicitudin ac sapien. Praesent gravida est ipsum, a commodo risus "
            "vulputate eu. Quisque sollicitudin ex in leo fermentum aliquet.</p>\n",
        )

    def test_missing_form_returns_not_found(self):
        response = self.client.get(
            reverse("api:form-product-details", kwargs={"uuid_or_slug": uuid.uuid4()})
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_no_product_returns_not_found(self):
        form = FormFactory.create(product=None)

        response = self.client.get(
            reverse("api:form-product-details", kwargs={"uuid_or_slug": form.uuid})
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_product_details_retrieved_for_external_product(self):
        product = ProductFactory.create(is_open_product=True)
        form = FormFactory.create(product=product)

        response = self.client.get(
            reverse("api:form-product-details", kwargs={"uuid_or_slug": form.uuid})
        )

        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response_data["name"], "open product")
        self.assertEqual(
            response_data["content"],
            "<p>Lorem ipsum dolor sit amet, consectetur adipiscing elit. Vestibulum "
            "porttitor pulvinar magna, at maximus diam maximus ut. Pellentesque "
            "facilisis bibendum felis et mollis. Mauris at augue ligula. Mauris viverra "
            "tempor eros, eu consequat risus lobortis scelerisque. Nam et luctus sapien. "
            "Vestibulum feugiat vestibulum arcu, a eleifend purus pharetra et. Sed "
            "scelerisque volutpat molestie. Mauris dapibus ex vel turpis condimentum, "
            "non rhoncus nulla hendrerit. Mauris ipsum odio, dapibus quis rutrum nec, "
            "sollicitudin ac sapien. Praesent gravida est ipsum, a commodo risus "
            "vulputate eu. Quisque sollicitudin ex in leo fermentum aliquet.</p>\n\n\n"
            "<p>Lorem ipsum dolor sit amet, consectetur adipiscing elit. Vestibulum "
            "porttitor pulvinar magna, at maximus diam maximus ut. Pellentesque facilisis "
            "bibendum felis et mollis. Mauris at augue ligula. Mauris viverra tempor "
            "eros, eu consequat risus lobortis scelerisque. Nam et luctus sapien. "
            "Vestibulum feugiat vestibulum arcu, a eleifend purus pharetra et. Sed "
            "scelerisque volutpat molestie. Mauris dapibus ex vel turpis condimentum, "
            "non rhoncus nulla hendrerit. Mauris ipsum odio, dapibus quis rutrum nec, "
            "sollicitudin ac sapien. Praesent gravida est ipsum, a commodo risus "
            "vulputate eu. Quisque sollicitudin ex in leo fermentum aliquet.</p>\n",
        )

    def test_product_details_for_external_product_with_label_filter(self):
        # assign a label to the Product Configuration
        self.product_config.content_labels = ["Eisen"]
        self.product_config.save()

        product = ProductFactory.create(is_open_product=True)
        form = FormFactory.create(product=product)

        response = self.client.get(
            reverse("api:form-product-details", kwargs={"uuid_or_slug": form.uuid})
        )

        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response_data["name"], "open product")
        self.assertEqual(
            response_data["content"],
            "<p>Lorem ipsum dolor sit amet, consectetur adipiscing elit. Vestibulum "
            "porttitor pulvinar magna, at maximus diam maximus ut. Pellentesque "
            "facilisis bibendum felis et mollis. Mauris at augue ligula. Mauris viverra "
            "tempor eros, eu consequat risus lobortis scelerisque. Nam et luctus sapien. "
            "Vestibulum feugiat vestibulum arcu, a eleifend purus pharetra et. Sed "
            "scelerisque volutpat molestie. Mauris dapibus ex vel turpis condimentum, "
            "non rhoncus nulla hendrerit. Mauris ipsum odio, dapibus quis rutrum nec, "
            "sollicitudin ac sapien. Praesent gravida est ipsum, a commodo risus "
            "vulputate eu. Quisque sollicitudin ex in leo fermentum aliquet.</p>\n",
        )

    def test_product_details_retrieved_for_local_product(self):
        product = ProductFactory.create(
            name="local product", information="Lorem ipsum dolor sit amet."
        )
        form = FormFactory.create(product=product)

        response = self.client.get(
            reverse("api:form-product-details", kwargs={"uuid_or_slug": form.uuid})
        )

        response_data = response.json()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response_data["name"], "local product")
        self.assertEqual(response_data["content"], "Lorem ipsum dolor sit amet.")

    @given(text=st.text())
    @patch(
        "maykin_api_clients.contrib.open_product.product_types.product_types.ProductTypeResource.list_content"
    )
    def test_simple_text_in_content_is_normally_rendered(self, mocked_content, text):
        mocked_content.return_value = [
            ProductTypeContent(
                uuid=UUID("0f74f34b-76a7-472b-9de3-abe3f1d59d94"),
                taal="en",
                content=text,
            )
        ]
        product = ProductFactory.create(is_open_product=True)

        product_details = get_product_details(product)

        self.assertIsInstance(product_details.content, str)

    @given(text=st.lists(VALID_MARKDOWN_SAMPLES | st.text()))
    @patch(
        "maykin_api_clients.contrib.open_product.product_types.product_types.ProductTypeResource.list_content"
    )
    def test_valid_markdown_in_content_rendered_as_str(self, mocked_content, text):
        mocked_content.return_value = [
            ProductTypeContent(
                uuid=UUID("0f74f34b-76a7-472b-9de3-abe3f1d59d94"),
                taal="en",
                content="".join(text),
            )
        ]
        product = ProductFactory.create(is_open_product=True)

        product_details = get_product_details(product)

        self.assertIsInstance(product_details.content, str)

    @given(
        text=st.lists(
            UNSAFE_HTML_SAMPLES
            | st.text(alphabet=st.characters(blacklist_characters="\x00"), max_size=50),
            min_size=1,
            max_size=6,
        )
    )
    @example(text=["<script>alert(1)</script>"])
    @patch(
        "maykin_api_clients.contrib.open_product.product_types.product_types.ProductTypeResource.list_content"
    )
    def test_unsafe_samples_in_content_are_escaped(self, mocked_content, text):
        mocked_content.return_value = [
            ProductTypeContent(
                uuid=UUID("0f74f34b-76a7-472b-9de3-abe3f1d59d94"),
                taal="en",
                content="".join(text),
            )
        ]
        product = ProductFactory.create(is_open_product=True)

        product_details = get_product_details(product)

        self.assertNotIn("<script", product_details.content)
        self.assertNotIn("<iframe", product_details.content)
        self.assertNotIn("<img", product_details.content)
        self.assertNotIn("<style", product_details.content)
        self.assertNotIn("<a href", product_details.content)
        self.assertNotIn("<div onclick=", product_details.content)
