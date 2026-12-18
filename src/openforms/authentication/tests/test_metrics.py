from django.test import TestCase

from rest_framework import serializers
from structlog.testing import capture_logs

from openforms.forms.tests.factories import (
    FormAuthenticationBackendFactory,
    FormFactory,
)
from openforms.plugins.registry import VENDOR_HINT_METRIC_LABEL

from ..base import BasePlugin
from ..contrib.demo.plugin import DemoBSNAuthentication, DemoKVKAuthentication
from ..registry import Registry

register = Registry()
register("bsn")(DemoBSNAuthentication)
register("kvk")(DemoKVKAuthentication)


class ReportPluginUsageTests(TestCase):
    def test_live_form_counts_reported(self):
        FormFactory.create(authentication_backend="bsn")
        FormFactory.create(authentication_backend="bsn")

        result = {
            plugin.identifier: count
            for plugin, count, _tags in register.report_plugin_usage()
        }

        self.assertEqual(result["bsn"], 2)
        self.assertEqual(result["kvk"], 0)

    def test_deleted_or_deactivated_forms_are_ignored(self):
        FormFactory.create(authentication_backend="bsn", active=False, deleted_=False)
        FormFactory.create(authentication_backend="kvk", active=True, deleted_=True)

        result = {
            plugin.identifier: count
            for plugin, count, _tags in register.report_plugin_usage()
        }

        self.assertEqual(result["bsn"], 0)
        self.assertEqual(result["kvk"], 0)

    def test_unregistered_auth_plugin_is_ignored(self):
        FormFactory.create(authentication_backend="missing_auth_plugin")

        with capture_logs() as logs:
            results = {
                plugin.identifier: count
                for plugin, count, _tags in register.report_plugin_usage()
            }

        self.assertEqual(results["bsn"], 0)
        self.assertEqual(results["kvk"], 0)
        self.assertNotIn("missing_auth_plugin", results)
        self.assertTrue(
            any(
                log.get("event") == "unknown_plugin_ignored"
                and log.get("plugin_id") == "missing_auth_plugin"
                for log in logs
            )
        )

    def test_report_includes_vendor_hint(self):
        class DummyPlugin(BasePlugin):
            def get_vendor_hint(self, options):
                return "https://api.example.com"

        custom_register = Registry()
        custom_register("dummy")(DummyPlugin)
        FormFactory.create(authentication_backend="dummy")

        reports = list(custom_register.report_plugin_usage())
        self.assertEqual(len(reports), 1)
        _plugin, count, tags = reports[0]
        self.assertEqual(count, 1)
        self.assertEqual(
            tags,
            {VENDOR_HINT_METRIC_LABEL: "https://api.example.com"},
        )

    def test_report_includes_vendor_hint_with_configuration_serializer(self):
        class ConfigSerializer(serializers.Serializer):
            service_url = serializers.URLField(
                default="https://auth.example.com/", required=False
            )

        class SerializedPlugin(BasePlugin):
            configuration_options = ConfigSerializer

            def get_vendor_hint(self, options):
                return options["service_url"]

        custom_register = Registry()
        custom_register("serialized")(SerializedPlugin)
        form = FormFactory.create()
        FormAuthenticationBackendFactory.create(
            form=form,
            backend="serialized",
            options={},
        )

        reports = list(custom_register.report_plugin_usage())
        self.assertEqual(len(reports), 1)
        _plugin, count, tags = reports[0]
        self.assertEqual(count, 1)
        self.assertEqual(
            tags,
            {VENDOR_HINT_METRIC_LABEL: "https://auth.example.com/"},
        )
