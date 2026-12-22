from django.core.exceptions import ValidationError
from django.test import tag
from django.urls import reverse
from django.utils.translation import gettext as _

import requests
import requests_mock
from django_webtest import WebTest
from maykin_2fa.test import disable_admin_mfa

from openforms.accounts.tests.factories import SuperUserFactory
from openforms.appointments.models import AppointmentsConfig
from openforms.utils.tests.cache import clear_caches
from openforms.utils.tests.logging import disable_logging

from ..constants import CustomerFields
from ..exceptions import QmaticException
from ..models import QmaticConfig
from .factories import ServiceFactory


@disable_admin_mfa()
class QmaticConfigAdminTests(WebTest):
    def setUp(self):
        super().setUp()

        self.addCleanup(clear_caches)

    def test_customer_fields_are_listed(self):
        superuser = SuperUserFactory.create()
        admin_url = reverse("admin:qmatic_qmaticconfig_change", args=(1,))
        change_page = self.app.get(admin_url, user=superuser)
        form = change_page.forms["qmaticconfig_form"]

        fields = form.fields["required_customer_fields"]
        self.assertGreater(len(fields), 1)
        checked_field_values = [field.value for field in fields if field.checked]
        for value in checked_field_values:
            with self.subTest(f"{value=}"):
                self.assertIn(value, CustomerFields)


@disable_admin_mfa()
@disable_logging()
class ApointmentConfigAdminTests(WebTest):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.user = SuperUserFactory.create()

    def setUp(self):
        super().setUp()

        self.addCleanup(clear_caches)

    @requests_mock.Mocker()
    def test_admin_while_service_is_down(self, m):
        appointments_config = AppointmentsConfig.get_solo()
        appointments_config.plugin = "qmatic"
        appointments_config.limit_to_location = "test"
        appointments_config.save()

        config = QmaticConfig.get_solo()
        config.service = ServiceFactory.create()
        config.save()

        m.get(requests_mock.ANY, exc=requests.RequestException)

        response = self.app.get(
            reverse(
                "admin:appointments_appointmentsconfig_change",
                args=(AppointmentsConfig.singleton_instance_id,),
            ),
            user=self.user,
        )
        self.assertEqual(response.status_code, 200)

        form = response.forms["appointmentsconfig_form"]

        self.assertEqual(form["plugin"].value, "qmatic")
        self.assertEqual(form["limit_to_location"].value, "test")

        error_node = response.pyquery(
            ".field-limit_to_location .openforms-error-widget .openforms-error-widget__column small"
        )
        self.assertNotIn(
            _(
                "Could not load data - enable and check the request logs for more details."
            ),
            error_node.text(),
        )

        form.submit()

        self.assertEqual(form["limit_to_location"].value, "test")

    @tag("gh-6952")
    def test_form_validation_when_using_qmatic_plugin_without_service(self):
        # Qmatic config without a service
        config = QmaticConfig.get_solo()
        assert config.service is None

        # Use Qmatic plugin for appointment config
        config = AppointmentsConfig.get_solo()
        config.plugin = "qmatic"

        with self.assertRaisesRegex(
            ValidationError,
            _("This plugin cannot be used because no service has been configured."),
        ):
            config.full_clean()

    @tag("gh-6952")
    @requests_mock.Mocker()
    def test_form_validation_when_using_qmatic_plugin_with_invalid_service(self, m):
        config = QmaticConfig.get_solo()
        config.service = ServiceFactory.create()
        config.save()

        m.get(requests_mock.ANY, exc=QmaticException)

        # Use Qmatic plugin for appointment config
        config = AppointmentsConfig.get_solo()
        config.plugin = "qmatic"

        with self.assertRaisesRegex(
            ValidationError,
            _("This plugin cannot be used because its configuration is invalid."),
        ):
            config.full_clean()

    @tag("gh-6952")
    def test_using_qmatic_plugin_without_service_does_not_block_access_to_appointment_config(
        self,
    ):
        # Qmatic config doesn't have a service
        config = QmaticConfig.get_solo()
        assert config.service is None

        # Use Qmatic plugin for appointment config
        appointment_config = AppointmentsConfig.get_solo()
        appointment_config.plugin = "qmatic"
        appointment_config.save()

        # Access appointment config in admin
        admin_url = reverse(
            "admin:appointments_appointmentsconfig_change",
            args=(AppointmentsConfig.singleton_instance_id,),
        )
        response = self.app.get(admin_url, user=self.user)

        self.assertEqual(response.status_code, 200)
        form = response.forms["appointmentsconfig_form"]

        self.assertEqual(form["plugin"].value, "qmatic")
        location = form["limit_to_location"]
        self.assertEqual(location.tag, "input")
        self.assertIn("disabled", location.attrs)
        self.assertEqual(
            location.attrs["placeholder"],
            _("Missing service configuration for this plugin"),
        )

    @tag("gh-6952")
    @requests_mock.Mocker()
    def test_using_qmatic_plugin_with_invalid_config_is_handled_gracefully(self, m):
        config = QmaticConfig.get_solo()
        config.service = ServiceFactory.create()
        config.save()

        m.get(requests_mock.ANY, exc=QmaticException)

        # Use Qmatic plugin for appointment config
        appointment_config = AppointmentsConfig.get_solo()
        appointment_config.plugin = "qmatic"
        appointment_config.save()

        # Access appointment config in admin
        admin_url = reverse(
            "admin:appointments_appointmentsconfig_change",
            args=(AppointmentsConfig.singleton_instance_id,),
        )
        response = self.app.get(admin_url, user=self.user)

        self.assertEqual(response.status_code, 200)
        form = response.forms["appointmentsconfig_form"]

        self.assertEqual(form["plugin"].value, "qmatic")
        location = form["limit_to_location"]
        self.assertEqual(location.tag, "input")
        self.assertNotIn("disabled", location.attrs)  # input is not disabled
