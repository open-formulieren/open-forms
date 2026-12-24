import json
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import tag
from django.urls import reverse
from django.utils.translation import gettext, gettext_lazy as _

import requests_mock
from django_webtest import WebTest
from maykin_2fa.test import disable_admin_mfa
from zgw_consumers.test.factories import ServiceFactory

from openforms.accounts.tests.factories import SuperUserFactory
from openforms.appointments.models import AppointmentsConfig
from openforms.utils.tests.cache import clear_caches

from ..constants import FIELD_TO_FORMIO_COMPONENT
from ..exceptions import JccRestException
from ..models import JccRestConfig


@disable_admin_mfa()
class JccRestAdminTests(WebTest):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.user = SuperUserFactory.create()

    def setUp(self):
        super().setUp()

        self.addCleanup(clear_caches)

    def test_form_has_configuration_components_populated(self):
        endpoint = reverse("admin:jcc_rest_jccrestconfig_change")
        response = self.app.get(endpoint, user=self.user)
        form = response.forms["jccrestconfig_form"]
        configuration_value = form.fields["configuration"][0].value

        actual_keys = set(
            c["key"] for c in json.loads(configuration_value)["components"]
        )
        expected_keys = set(FIELD_TO_FORMIO_COMPONENT.keys())

        self.assertEqual(actual_keys, expected_keys)

    @patch("openforms.appointments.contrib.jcc_rest.forms.CustomerFields")
    def test_form_validation_with_missing_keys(self, m):
        m.values = ["initial", "another"]

        endpoint = reverse("admin:jcc_rest_jccrestconfig_change")
        response = self.app.get(endpoint, user=self.user)
        form = response.forms["jccrestconfig_form"]

        form["configuration"].value = json.dumps(
            {"components": [{"type": "textfield", "key": "initial"}]}
        )

        response = form.submit()

        error_items = response.html.select("ul.errorlist li")
        error_texts = [li.text.strip() for li in error_items]

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            error_texts[1],
            _("Required keys are missing: {keys}.").format(keys="another"),
        )

    @patch("openforms.appointments.contrib.jcc_rest.forms.CustomerFields")
    def test_form_validation_with_modified_keys(self, m):
        m.values = ["initial"]

        endpoint = reverse("admin:jcc_rest_jccrestconfig_change")
        response = self.app.get(endpoint, user=self.user)
        form = response.forms["jccrestconfig_form"]

        form["configuration"].value = json.dumps(
            {"components": [{"type": "textfield", "key": "another"}]}
        )

        response = form.submit()

        error_items = response.html.select("ul.errorlist li")
        error_texts = [li.text.strip() for li in error_items]

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            error_texts[1],
            _("Unknown component keys: {keys}.").format(keys="another"),
        )
        self.assertEqual(
            error_texts[2],
            _("Required keys are missing: {keys}.").format(keys="initial"),
        )

    @tag("gh-6952")
    def test_form_validation_when_using_jcc_rest_plugin_without_service(self):
        # JCC rest config without a service
        config = JccRestConfig.get_solo()
        assert config.service is None

        # Use JCC rest plugin for appointment config
        config = AppointmentsConfig.get_solo()
        config.plugin = "jcc_rest"

        with self.assertRaisesMessage(
            ValidationError,
            gettext(
                "This plugin cannot be used because no service has been configured."
            ),
        ):
            config.full_clean()

    @tag("gh-6952")
    @requests_mock.Mocker()
    def test_form_validation_when_using_jcc_rest_plugin_with_invalid_service(self, m):
        config = JccRestConfig.get_solo()
        config.service = ServiceFactory.create()
        config.save()

        m.get(requests_mock.ANY, exc=JccRestException)

        # Use JCC rest plugin for appointment config
        config = AppointmentsConfig.get_solo()
        config.plugin = "jcc_rest"

        with self.assertRaisesRegex(
            ValidationError,
            gettext("This plugin cannot be used because its configuration is invalid."),
        ):
            config.full_clean()

    @tag("gh-6952")
    def test_using_jcc_rest_plugin_without_service_does_not_block_access_to_appointment_config(
        self,
    ):
        # JCC config doesn't have a service
        config = JccRestConfig.get_solo()
        assert config.service is None

        # Use JCC plugin for appointment config
        appointment_config = AppointmentsConfig.get_solo()
        appointment_config.plugin = "jcc_rest"
        appointment_config.save()

        # Access appointment config in admin
        admin_url = reverse(
            "admin:appointments_appointmentsconfig_change",
            args=(AppointmentsConfig.singleton_instance_id,),
        )
        response = self.app.get(admin_url, user=self.user)

        self.assertEqual(response.status_code, 200)
        form = response.forms["appointmentsconfig_form"]

        self.assertEqual(form["plugin"].value, "jcc_rest")
        location = form["limit_to_location"]
        self.assertEqual(location.tag, "input")
        self.assertIn("disabled", location.attrs)
        self.assertEqual(
            location.attrs["placeholder"],
            _("Missing service configuration for this plugin"),
        )

    @tag("gh-6952")
    @requests_mock.Mocker()
    def test_using_jcc_rest_plugin_with_invalid_config_is_handled_gracefully(self, m):
        config = JccRestConfig.get_solo()
        config.service = ServiceFactory.create()
        config.save()

        m.get(requests_mock.ANY, exc=JccRestException)

        # Use JCC plugin for appointment config
        appointment_config = AppointmentsConfig.get_solo()
        appointment_config.plugin = "jcc_rest"
        appointment_config.save()

        # Access appointment config in admin
        admin_url = reverse(
            "admin:appointments_appointmentsconfig_change",
            args=(AppointmentsConfig.singleton_instance_id,),
        )
        response = self.app.get(admin_url, user=self.user)

        self.assertEqual(response.status_code, 200)
        form = response.forms["appointmentsconfig_form"]

        self.assertEqual(form["plugin"].value, "jcc_rest")
        location = form["limit_to_location"]
        self.assertEqual(location.tag, "input")
        self.assertNotIn("disabled", location.attrs)  # input is not disabled
