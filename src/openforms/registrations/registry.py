from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable

import structlog

from openforms.plugins.registry import (
    BaseRegistry,
    PluginUsageReport,
)

from .base import BasePlugin

logger = structlog.stdlib.get_logger(__name__)


class Registry(BaseRegistry[BasePlugin]):
    """
    A registry for registrations module plugins.
    """

    module = "registrations"

    def check_plugin(self, plugin: BasePlugin):
        if not plugin.configuration_options:
            raise ValueError(
                "Please specify 'configuration_options' attribute for plugin class."
            )

    def report_plugin_usage(self) -> Iterable[PluginUsageReport]:
        from openforms.forms.models import Form, FormRegistrationBackend

        usage_counts: dict[str, Counter[str | None]] = defaultdict(Counter)

        active_registration_backends = FormRegistrationBackend.objects.filter(
            form__in=Form.objects.live()
        ).iterator()

        for backend in active_registration_backends:
            if backend.backend not in self:
                logger.warning(
                    "unknown_plugin_ignored",
                    plugin_id=backend.backend,
                    form_uuid=str(backend.form.uuid),
                )
                continue

            plugin = self[backend.backend]
            serializer = plugin.configuration_options(
                data=backend.options,
                context={"validate_business_logic": False},
            )
            # Don't raise exceptions here to avoid (possibly) spamming our error
            # monitoring if the configuration is invalid.
            if serializer.is_valid():
                vendor_hints = plugin.get_vendor_hints(serializer.validated_data)
            else:
                logger.warning(
                    "retrieving_vendor_hint_failed",
                    reason="invalid_options",
                    plugin_id=backend.backend,
                    form_uuid=str(backend.form.uuid),
                )
                vendor_hints = [None]

            # The `[None]` is used to ensure the plugin is counted anyway if it doesn't
            # have any vendor hints. TODO: should this be decoupled more?
            usage_counts[plugin.identifier].update(vendor_hints or [None])

        yield from self._build_usage_report(usage_counts)


# Sentinel to provide the default registry. You an easily instantiate another
# :class:`Registry` object to use as dependency injection in tests.
register = Registry()
register.set_as_metric_reporter()
