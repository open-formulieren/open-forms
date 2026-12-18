from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable

import structlog

from openforms.forms.models import Form, FormVariable
from openforms.plugins.registry import (
    BaseRegistry,
    PluginUsageReport,
)

from .base import BasePlugin

logger = structlog.stdlib.get_logger(__name__)


class Registry(BaseRegistry[BasePlugin]):
    """
    A registry for the prefill module plugins.
    """

    module = "prefill"

    def report_plugin_usage(self) -> Iterable[PluginUsageReport]:
        usage_counts: dict[str, Counter[str | None]] = defaultdict(Counter)

        active_form_variables = (
            FormVariable.objects.exclude(prefill_plugin="")
            .filter(form__in=Form.objects.live())
            .iterator()
        )

        for form_variable in active_form_variables:
            if form_variable.prefill_plugin not in self:
                logger.warning(
                    "unknown_plugin_ignored",
                    plugin_id=form_variable.prefill_plugin,
                    form_uuid=str(form_variable.form.uuid),
                    form_variable=form_variable.key,
                )
                continue

            plugin = self[form_variable.prefill_plugin]
            serializer = plugin.options(data=form_variable.prefill_options)

            # Don't raise exceptions here to avoid (possibly) spamming our error
            # monitoring if the configuration is invalid.
            if serializer.is_valid():
                vendor_hints = plugin.get_vendor_hints(serializer.validated_data)
            else:  # pragma: no cover
                logger.warning(
                    "retrieving_vendor_hint_failed",
                    reason="invalid_options",
                    plugin_id=form_variable.prefill_plugin,
                    form_uuid=str(form_variable.form.uuid),
                    form_variable=form_variable.key,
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
