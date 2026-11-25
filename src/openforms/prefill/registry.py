from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

import structlog

from openforms.forms.models import Form, FormVariable
from openforms.plugins.registry import (
    VENDOR_HINT_METRIC_LABEL,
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
        usage_counts: dict[tuple[BasePlugin, str | None], int] = defaultdict(int)

        active_form_variables = (
            FormVariable.objects.exclude(prefill_plugin="")
            .filter(form__in=Form.objects.live())
            .iterator()
        )

        for form_variable in active_form_variables:
            if form_variable.prefill_plugin not in self:
                logger.warning(
                    "ignore_unknown_plugin",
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
                vendor_hint = plugin.get_vendor_hint(serializer.validated_data)
            else:
                logger.warning(
                    "failed_retrieving_vendor_hint",
                    reason="invalid_options",
                    plugin_id=form_variable.prefill_plugin,
                    form_uuid=str(form_variable.form.uuid),
                    form_variable=form_variable.key,
                )
                vendor_hint = None

            usage_counts[(plugin, vendor_hint)] += 1

        for plugin in self:
            plugin_usages = {k: v for k, v in usage_counts.items() if k[0] == plugin}

            if not plugin_usages:
                yield plugin, 0, {}
            else:
                for (p, vendor_hint), count in plugin_usages.items():
                    tags = (
                        {VENDOR_HINT_METRIC_LABEL: vendor_hint} if vendor_hint else {}
                    )
                    yield p, count, tags


# Sentinel to provide the default registry. You an easily instantiate another
# :class:`Registry` object to use as dependency injection in tests.
register = Registry()
register.set_as_metric_reporter()
