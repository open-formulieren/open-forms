from django.test import TestCase

from rest_framework import serializers
from structlog.testing import capture_logs

from openforms.forms.tests.factories import (
    FormFactory,
    FormRegistrationBackendFactory,
)

from ..base import BasePlugin
from ..contrib.demo.plugin import DemoRegistration
from ..registry import Registry

register = Registry()
register("demo1")(DemoRegistration)
register("demo2")(DemoRegistration)


class ReportPluginUsageTests(TestCase):
    def test_live_form_counts_reported(self):
        FormFactory.create(registration_backend="demo1")
        FormFactory.create(registration_backend="demo1")

        result = {
            plugin.identifier: (count, tags)
            for plugin, count, tags in register.report_plugin_usage()
        }

        self.assertEqual(result["demo1"][0], 2)
        self.assertEqual(result["demo2"][0], 0)
        self.assertEqual(result["demo1"][1], {})
        self.assertEqual(result["demo2"][1], {})

    def test_deleted_or_deactivated_forms_are_ignored(self):
        FormFactory.create(registration_backend="demo1", active=False, deleted_=False)
        FormFactory.create(registration_backend="demo2", active=True, deleted_=True)

        result = {
            plugin.identifier: (count, tags)
            for plugin, count, tags in register.report_plugin_usage()
        }

        self.assertEqual(result["demo1"][0], 0)
        self.assertEqual(result["demo2"][0], 0)
        self.assertEqual(result["demo1"][1], {})
        self.assertEqual(result["demo2"][1], {})

    def test_unregistered_registration_plugin_is_ignored(self):
        FormFactory.create(registration_backend="missing_registration_plugin")

        with capture_logs() as logs:
            result = {
                plugin.identifier: (count, tags)
                for plugin, count, tags in register.report_plugin_usage()
            }

        self.assertEqual(result["demo1"][0], 0)
        self.assertEqual(result["demo2"][0], 0)
        self.assertNotIn("missing_registration_plugin", result)
        self.assertTrue(
            any(
                log.get("event") == "unknown_plugin_ignored"
                and log.get("plugin_id") == "missing_registration_plugin"
                for log in logs
            )
        )

    def test_report_includes_vendor_hint(self):
        class DummyPlugin(BasePlugin):
            def register_submission(self, submission, options):
                pass

            def get_vendor_hints(self, options):
                return ["https://service.example.com/"]

        custom_register = Registry()
        custom_register("serialized")(DummyPlugin)
        FormRegistrationBackendFactory.create(
            backend="serialized",
            options={},
        )

        reports = list(custom_register.report_plugin_usage())
        self.assertEqual(len(reports), 1)
        _plugin, count, tags = reports[0]
        self.assertEqual(count, 1)
        self.assertEqual(
            tags, {"openforms.plugin.vendor_hint": "https://service.example.com/"}
        )

    def test_report_includes_vendor_hint_with_configuration_serializer(self):
        class ConfigSerializer(serializers.Serializer):
            service_url = serializers.URLField(
                default="https://service.example.com/", required=False
            )

        class SerializedPlugin(BasePlugin):
            configuration_options = ConfigSerializer

            def register_submission(self, submission, options):
                pass

            def get_vendor_hints(self, options):
                return [options["service_url"]]

        custom_register = Registry()
        custom_register("serialized")(SerializedPlugin)
        FormRegistrationBackendFactory.create(
            backend="serialized",
            options={},
        )

        reports = list(custom_register.report_plugin_usage())
        self.assertEqual(len(reports), 1)
        _plugin, count, tags = reports[0]
        self.assertEqual(count, 1)
        self.assertEqual(
            tags, {"openforms.plugin.vendor_hint": "https://service.example.com/"}
        )

    def test_report_counts_each_vendor_hint(self):
        class MultiHintPlugin(BasePlugin):
            def register_submission(self, submission, options):
                pass

            def get_vendor_hints(self, options):
                return ["https://a.example.com/", "https://b.example.com/"]

        custom_register = Registry()
        custom_register("multi")(MultiHintPlugin)
        FormRegistrationBackendFactory.create_batch(2, backend="multi", options={})

        result = {
            tags["openforms.plugin.vendor_hint"]: count
            for _plugin, count, tags in custom_register.report_plugin_usage()
        }

        self.assertEqual(
            result, {"https://a.example.com/": 2, "https://b.example.com/": 2}
        )

    def test_plugin_without_vendor_hints_is_still_counted(self):
        # demo plugin does not override ``get_vendor_hints``
        FormRegistrationBackendFactory.create(backend="demo1", options={})

        reports = [
            (count, tags)
            for plugin, count, tags in register.report_plugin_usage()
            if plugin.identifier == "demo1"
        ]

        self.assertEqual(reports, [(1, {})])

    def test_plugin_with_invalid_options_is_still_counted(self):
        class ConfigSerializer(serializers.Serializer):
            service_url = serializers.URLField()

        class SerializedPlugin(BasePlugin):
            configuration_options = ConfigSerializer

            def register_submission(self, submission, options):
                pass

            def get_vendor_hints(self, options):
                return [options["service_url"]]

        custom_register = Registry()
        custom_register("serialized")(SerializedPlugin)
        FormRegistrationBackendFactory.create(
            backend="serialized", options={"service_url": "not a url"}
        )

        with capture_logs() as logs:
            reports = list(custom_register.report_plugin_usage())

        self.assertEqual(len(reports), 1)
        _plugin, count, tags = reports[0]
        self.assertEqual(count, 1)
        self.assertEqual(tags, {})
        self.assertTrue(
            any(log.get("event") == "retrieving_vendor_hint_failed" for log in logs)
        )
