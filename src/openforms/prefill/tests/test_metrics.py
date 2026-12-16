from django.test import TestCase

from rest_framework import serializers
from structlog.testing import capture_logs

from openforms.forms.tests.factories import FormFactory, FormVariableFactory

from ..base import BasePlugin
from ..registry import Registry
from .utils import get_test_register

register = get_test_register()  # only has the demo plugin


CONFIGURATION = {
    "display": "form",
    "components": [
        {
            "key": "voornamen",
            "type": "textfield",
            "label": "Voornamen",
            "prefill": {
                "plugin": "demo",
                "attribute": "random_string",
            },
            "multiple": False,
        },
        {
            "key": "age",
            "type": "number",
            "label": "Age",
            "prefill": {
                "plugin": "demo",
                "attribute": "random_number",
            },
            "multiple": False,
        },
    ],
}


class ReportPluginUsageTests(TestCase):
    def test_report_counts_from_live_forms(self):
        FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition__configuration=CONFIGURATION,
        )
        FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition__configuration=CONFIGURATION,
            deleted_=True,
        )
        FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition__configuration=CONFIGURATION,
            active=False,
        )

        result = {
            plugin.identifier: (count, tags)
            for plugin, count, tags in register.report_plugin_usage()
        }

        self.assertEqual(result["demo"][0], 2)
        self.assertEqual(result["demo"][1], {})

    def test_includes_user_defined_variables(self):
        FormVariableFactory.create(
            user_defined=True, prefill_plugin="demo", prefill_attribute="random_number"
        )
        FormVariableFactory.create(
            form__active=False,
            user_defined=True,
            prefill_plugin="demo",
            prefill_attribute="random_number",
        )
        FormVariableFactory.create(
            form__deleted_=True,
            user_defined=True,
            prefill_plugin="demo",
            prefill_attribute="random_number",
        )

        result = {
            plugin.identifier: (count, tags)
            for plugin, count, tags in register.report_plugin_usage()
        }

        self.assertEqual(result["demo"][0], 1)
        self.assertEqual(result["demo"][1], {})

    def test_unregistered_prefill_plugin_is_ignored(self):
        FormVariableFactory.create(
            user_defined=True,
            prefill_plugin="non_existent_plugin",
            prefill_attribute="random_number",
        )

        with capture_logs() as logs:
            result = {
                plugin.identifier: (count, tags)
                for plugin, count, tags in register.report_plugin_usage()
            }

        self.assertEqual(result["demo"][0], 0)
        self.assertEqual(result["demo"][1], {})
        self.assertNotIn("non_existent_plugin", result)
        self.assertTrue(
            any(
                log.get("event") == "unknown_plugin_ignored"
                and log.get("plugin_id") == "non_existent_plugin"
                for log in logs
            )
        )

    def test_report_includes_vendor_hint(self):
        class DummyPlugin(BasePlugin):
            def get_vendor_hints(self, options):
                return ["https://api.example.com", "https://api.example2.com"]

        custom_register = Registry()
        custom_register("dummy")(DummyPlugin)
        FormVariableFactory.create(
            user_defined=True,
            prefill_plugin="dummy",
            prefill_attribute="random_number",
        )

        reports = list(custom_register.report_plugin_usage())
        self.assertEqual(len(reports), 2)
        report_1, report_2 = reports

        self.assertEqual(report_1[0].identifier, "dummy")
        self.assertEqual(report_1[1], 1)
        self.assertEqual(
            report_1[2], {"openforms.plugin.vendor_hint": "https://api.example.com"}
        )

        self.assertEqual(report_2[0].identifier, "dummy")
        self.assertEqual(report_2[1], 1)
        self.assertEqual(
            report_2[2], {"openforms.plugin.vendor_hint": "https://api.example2.com"}
        )

    def test_report_includes_vendor_hint_with_configuration_serializer(self):
        class ConfigSerializer(serializers.Serializer):
            service_url = serializers.URLField(
                default="https://service.example.com/", required=False
            )

        class SerializedPlugin(BasePlugin):
            options = ConfigSerializer

            def get_vendor_hints(self, options):
                return [options["service_url"]]

        custom_register = Registry()
        custom_register("serialized")(SerializedPlugin)
        FormVariableFactory.create(
            user_defined=True,
            prefill_plugin="serialized",
            prefill_attribute="random_number",
        )

        reports = list(custom_register.report_plugin_usage())
        self.assertEqual(len(reports), 1)
        plugin, count, tags = reports[0]
        self.assertEqual(plugin.identifier, "serialized")
        self.assertEqual(count, 1)
        self.assertEqual(
            tags, {"openforms.plugin.vendor_hint": "https://service.example.com/"}
        )
