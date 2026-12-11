from datetime import timedelta
from functools import partial

from django.db import DatabaseError, transaction
from django.utils import timezone

import msgspec
import structlog
from celery_once import QueueOnce

from formio import FormioConfig, InvalidFormioTree
from openforms.logging import audit_logger

from ..celery import app
from .models import Form, FormDefinition

logger = structlog.stdlib.get_logger(__name__)


@app.task(ignore_result=True)
def activate_forms():
    """Activate all the forms that should be activated by the specific date and time."""
    now = timezone.now()
    forms = Form.objects.filter(
        active=False,
        _is_deleted=False,
        activate_on__lte=now,
        activate_on__gt=now - timedelta(minutes=5),
    )

    for form in forms:
        log = logger.bind(form_id=form.pk, name=form.admin_name)
        audit_log = audit_logger.bind(**structlog.get_context(log))
        with transaction.atomic():
            log.info("form_activation")
            try:
                form.activate()
            except DatabaseError as exc:
                log.error("form_activation_failure", exc_info=exc)
            else:
                transaction.on_commit(partial(audit_log.info, "form_activated"))


@app.task(ignore_result=True)
def deactivate_forms():
    """Deactivate all the forms that should be deactivated by the specific date and time."""
    now = timezone.now()
    forms = Form.objects.live().filter(
        deactivate_on__lte=now, deactivate_on__gt=now - timedelta(minutes=5)
    )

    for form in forms:
        log = logger.bind(form_id=form.pk, name=form.admin_name)
        audit_log = audit_logger.bind(**structlog.get_context(log))
        with transaction.atomic():
            log.info("form_deactivation")
            try:
                form.deactivate()
            except DatabaseError as exc:
                log.error("form_deactivation_failure", exc_info=exc)
            else:
                transaction.on_commit(partial(audit_log.info, "form_deactivated"))


@app.task(base=QueueOnce, ignore_result=True)
def run_formio_config_diagnostics(*, form_definition_id: int) -> bool:
    fd = FormDefinition.objects.get(pk=form_definition_id)
    log = logger.bind(form_definition_id=fd.pk, slug=fd.slug, name=fd.name)

    formio_config = FormioConfig(
        name=fd.name, components=fd.configuration.get("components", [])
    )
    try:
        num_components = len(formio_config.tree)
    except msgspec.ValidationError as exc:
        log.warning(
            "invalid_formio_configuration_detected",
            reason="does_not_pass_component_definitions",
            error_message=str(exc),
        )
        return False
    except InvalidFormioTree as exc:
        log.warning(
            "invalid_formio_configuration_detected",
            reason=str(exc),  # the error message of the exception
        )
        return False
    else:
        log.info(
            "valid_formio_configuration_received",
            num_components=num_components,
        )
        return True
