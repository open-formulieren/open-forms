import traceback

from django.db import transaction
from django.utils import timezone

import structlog
from celery import group
from celery_once import QueueOnce
from glom import assign
from rest_framework.exceptions import ValidationError

from openforms.celery import app
from openforms.config.models import GlobalConfiguration
from openforms.formio.registry import register as formio_registry
from openforms.formio.service import _convert_legacy_component, dump_to_legacy
from openforms.formio.typing.base import Component
from openforms.logging import audit_logger
from openforms.submissions.constants import (
    ComponentPreRegistrationStatuses,
    PostSubmissionEvents,
    RegistrationStatuses,
)
from openforms.submissions.form_logic import check_submission_logic
from openforms.submissions.models import Submission
from openforms.submissions.public_references import set_submission_reference

from .exceptions import RegistrationFailed
from .registry import Registry
from .service import get_registration_plugin

logger = structlog.stdlib.get_logger(__name__)


@app.task(base=QueueOnce)
def pre_registration(submission_id: int, event: PostSubmissionEvents) -> None:
    submission = Submission.objects.get(id=submission_id)
    form = submission.form
    structlog.contextvars.bind_contextvars(
        form=form.admin_name,
        submission_uuid=str(submission.uuid),
    )
    log = logger.bind(
        action="registrations.pre_registration",
        submission_uuid=str(submission.uuid),
        trigger=event,
    )
    audit_log = audit_logger.bind(**structlog.get_context(log))

    if not submission.completed_on:
        # This should never happen. Pre-registration shouldn't be attempted for a
        # submission that is not complete.
        log.error("submission_not_completed")
        return

    if submission.pre_registration_completed:
        return

    config = GlobalConfiguration.get_solo()
    if (num_attempts := submission.registration_attempts) >= (
        max_num := config.registration_attempt_limit
    ):
        log.debug(
            "max_registration_attempts_exceeded",
            num_attempts=num_attempts,
            max_num=max_num,
            outcome="skip_pre_registration",
        )
        return

    registration_plugin = get_registration_plugin(submission)
    plugin_repr = (
        None if registration_plugin is None else registration_plugin.identifier
    )
    log = log.bind(plugin=plugin_repr)
    audit_log = audit_log.bind(plugin=registration_plugin)

    with transaction.atomic():
        if not registration_plugin:
            log.info("generate_submission_reference")
            set_submission_reference(submission)
            structlog.contextvars.bind_contextvars(
                public_reference=submission.public_registration_reference
            )
            submission.pre_registration_completed = True
            submission.save()
            return

        assert submission.registration_backend is not None
        options_serializer = registration_plugin.configuration_options(
            data=submission.registration_backend.options,
            context={"validate_business_logic": False},
        )

        log.debug("validate_registration_plugin_options")
        try:
            options_serializer.is_valid(raise_exception=True)
        except ValidationError as exc:
            log.debug("abort")
            audit_log.warning(
                "pre_registration_failure", reason="invalid_options", exc_info=exc
            )

            set_submission_reference(submission)
            submission.save_registration_status(
                RegistrationStatuses.failed,
                {"traceback": traceback.format_exc()},
                record_attempt=True,
            )

            if event == PostSubmissionEvents.on_retry:
                raise exc
            return

        # If we are retrying, then an internal registration reference has been set. We
        # keep track of it.
        if event == PostSubmissionEvents.on_retry:
            if not submission.registration_result:
                submission.registration_result = {}

            log.debug(
                "store_temporary_internal_reference",
                public_reference=submission.public_registration_reference,
            )
            assign(
                submission.registration_result,
                "temporary_internal_reference",
                submission.public_registration_reference,
                missing=dict,
            )
            submission.save()

    plugin_options = options_serializer.validated_data

    try:
        # If an `initial_data_reference` was passed, we must verify that the
        # authenticated user is the owner of the referenced object
        has_initial_data_reference = bool(submission.initial_data_reference)
        log.info("verify_initial_data_ownership", skip=not has_initial_data_reference)
        if has_initial_data_reference:
            # may raise PermissionDenied
            # XXX: audit logging inside this check is likely lost when the outer
            # transaction block rolls back. See
            # https://github.com/open-formulieren/open-forms/pull/4696/files#r1863209778
            registration_plugin.verify_initial_data_ownership(
                submission, plugin_options
            )

        result = registration_plugin.pre_register_submission(submission, plugin_options)
    except Exception as exc:
        log.exception("registrations.error", exc_info=exc)
        log.debug("abort")
        audit_log.exception("pre_registration_failure", exc_info=exc)

        set_submission_reference(submission)
        submission.save_registration_status(
            RegistrationStatuses.failed, {"traceback": traceback.format_exc()}
        )

        if event == PostSubmissionEvents.on_retry:
            raise exc
        return

    log.debug("assign_registration_reference")
    if not result.reference:
        set_submission_reference(submission)
    else:
        submission.public_registration_reference = result.reference
    structlog.contextvars.bind_contextvars(
        public_reference=submission.public_registration_reference
    )

    if not submission.registration_result:
        submission.registration_result = {}

    log.debug("clear_error_information")
    if "traceback" in submission.registration_result:
        del submission.registration_result["traceback"]

    if result.data is not None:
        submission.registration_result.update(result.data)

    submission.pre_registration_completed = True
    submission.save()
    log.info("completed")


@app.task(base=QueueOnce, ignore_result=False)
def register_submission(submission_id: int, event: PostSubmissionEvents | str) -> None:
    """
    Attempt to register the submission with the configured backend.

    Note that there are different triggers that can kick off this task:

    * form submission :func:`openforms.submissions.tasks.on_completion` flow
    * celery beat retry flow
    * admin action to retry the submission

    We should only allow a single registration attempt to run at a given time for a
    given submission. This is achieved through the :class:`QueueOnce` task base class
    from celery-once. While the task is already scheduled, subsequent schedule requests
    will not schedule the task _again_ to celery.

    Submission registration is only executed for "completed" forms, and is delegated
    to the underlying registration backend (if set).
    """
    submission = Submission.objects.select_related("auth_info", "form").get(
        id=submission_id
    )
    form = submission.form
    structlog.contextvars.bind_contextvars(
        form=form.admin_name,
        submission_uuid=str(submission.uuid),
        public_reference=submission.public_registration_reference,
    )
    log = logger.bind(
        action="registrations.main_registration",
        trigger=event,
        submission_uuid=str(submission.uuid),
    )
    audit_log = audit_logger.bind(**structlog.get_context(log))

    if submission.registration_status == RegistrationStatuses.success:
        # if it's already successfully registered, do not overwrite that.
        return

    if not submission.completed_on:
        # This should never happen. Registration shouldn't be attempted for a submission that is not complete.
        log.error("submission_not_completed", outcome="skip")
        return

    if not submission.pre_registration_completed:
        log.debug("pre_registration_not_completed", outcome="skip")
        return

    if submission.cosign_state.is_waiting:
        audit_log.info("skipped_registration", reason="cosign_required", outcome="skip")
        return

    config = GlobalConfiguration.get_solo()
    if (
        config.wait_for_payment_to_register
        and submission.payment_required
        and not submission.payment_user_has_paid
    ):
        audit_log.info(
            "skipped_registration", reason="payment_not_received", outcome="skip"
        )
        return

    audit_log.info("registration_start")

    if (num_attempts := submission.registration_attempts) >= (
        max_num := config.registration_attempt_limit
    ):
        # if it fails after this many attempts we give up
        audit_log.debug(
            "max_registration_attempts_exceeded",
            num_attempts=num_attempts,
            max_num=max_num,
            outcome="skip",
        )
        return

    submission.last_register_date = timezone.now()
    submission.registration_status = RegistrationStatuses.in_progress
    submission.registration_attempts += 1
    submission.save(
        update_fields=[
            "last_register_date",
            "registration_status",
            "registration_attempts",
        ]
    )

    # figure out which registry and backend to use from the model field used
    backend_config = submission.registration_backend

    if not backend_config or not backend_config.backend:
        audit_log.info(
            "registration_completed", reason="no_registration_plugin_configured"
        )
        submission.save_registration_status(RegistrationStatuses.success, None)
        return

    registry = backend_config._meta.get_field("backend").registry  # pyright: ignore[reportAttributeAccessIssue]
    assert isinstance(registry, Registry)
    backend = backend_config.backend

    log.debug("resolve_plugin", plugin_id=backend)
    plugin = registry[backend]
    log = log.bind(plugin=plugin.identifier)
    audit_log = audit_log.bind(plugin=plugin)

    if not plugin.is_enabled:
        exc = RegistrationFailed("Registration plugin is not enabled")
        audit_log.info("registration_failure", reason="plugin_disabled", exc_info=exc)
        submission.save_registration_status(
            RegistrationStatuses.failed,
            {"traceback": "".join(traceback.format_exception(exc))},
        )
        if event == PostSubmissionEvents.on_retry:
            raise exc
        return

    log.debug("deserialize_and_validate_registration_plugin_options")
    options_serializer = plugin.configuration_options(
        data=backend_config.options,
        context={"validate_business_logic": False},
    )

    try:
        options_serializer.is_valid(raise_exception=True)
    except ValidationError as exc:
        audit_log.warning(
            "registration_failure", reason="invalid_options", exc_info=exc
        )
        submission.save_registration_status(
            RegistrationStatuses.failed, {"traceback": traceback.format_exc()}
        )
        if event == PostSubmissionEvents.on_retry:
            raise exc
        return

    log.debug("call_plugin")
    try:
        result = plugin.register_submission(
            submission, options_serializer.validated_data
        )
    except RegistrationFailed as exc:
        audit_log.warning("registration_failure", exc_info=exc)
        submission.save_registration_status(
            RegistrationStatuses.failed, {"traceback": traceback.format_exc()}
        )
        if event == PostSubmissionEvents.on_retry:
            raise exc
        return
    except Exception as exc:
        audit_log.exception("registration_failure", exc_info=exc)
        submission.save_registration_status(
            RegistrationStatuses.failed, {"traceback": traceback.format_exc()}
        )
        if event == PostSubmissionEvents.on_retry:
            raise exc
        return

    audit_log.info("registration_success")
    if (
        config.wait_for_payment_to_register
        and event == PostSubmissionEvents.on_payment_complete
    ):
        submission.payments.mark_registered()
        log.info("marked_payments_registered")

    submission.save_registration_status(RegistrationStatuses.success, result or {})
    log.info("done")


def update_registration_with_confirmation_email(submission_id: int) -> None:
    log = logger.bind(
        action="registrations.update_registration_with_confirmation_email"
    )

    submission = Submission.objects.get(id=submission_id)
    log = log.bind(submission_uuid=str(submission.uuid))
    audit_log = audit_logger.bind(**structlog.get_context(log))

    if submission.registration_status != RegistrationStatuses.success:
        log.info(
            "update_registration_with_confirmation_email_aborted",
            reason="main_registration_not_successful",
        )
        return

    plugin = get_registration_plugin(submission)
    if plugin is None:
        audit_log.info(
            "update_registration_with_confirmation_email_completed",
            reason="no_plugin_is_configured",
        )
        return
    audit_log = audit_log.bind(plugin=plugin)

    if not plugin.is_enabled:
        audit_log.info(
            "update_registration_with_confirmation_email_failed",
            reason="plugin_is_disabled",
        )
        return

    assert submission.registration_backend is not None
    options_serializer = plugin.configuration_options(
        data=submission.registration_backend.options,
        context={"validate_business_logic": False},
    )

    try:
        options_serializer.is_valid(raise_exception=True)
    except ValidationError as exc:
        audit_log.warning(
            "update_registration_with_confirmation_email_failed",
            reason="invalid_options",
            exc_info=exc,
        )
        return

    assert submission.registration_result is not None
    try:
        result = plugin.update_registration_with_confirmation_email(
            submission, options_serializer.validated_data
        )
    except (RegistrationFailed, Exception) as exc:
        audit_log.warning(
            "update_registration_with_confirmation_email_failed", exc_info=exc
        )
        submission.registration_result["update_with_confirmation_emails_traceback"] = (
            traceback.format_exc()
        )
        submission.save(update_fields=["registration_result"])
        return

    if result:
        submission.registration_result.update(result)
    submission.save(update_fields=["registration_result"])
    audit_log.info("update_registration_with_confirmation_email_done")


@app.task(ignore_result=True)
def execute_component_pre_registration(
    submission_id: int, component: Component
) -> None:
    component_type = component["type"]
    # TODO: make sure the whole formio configuration wrapper operates on msgspec
    # structs instead, and use a custom celery serializer maybe?
    _component = _convert_legacy_component(component)

    component_key = _component.key
    submission = Submission.objects.get(id=submission_id)
    audit_log = audit_logger.bind(
        action="formio.component_pre_registration",
        submission_uuid=str(submission.uuid),
        component_key=component_key,
        component_type=component_type,
    )
    audit_log.info("component_pre_registration_start")

    state = submission.variables_state
    component_var = state.variables[component_key]

    # if it's already completed
    config = GlobalConfiguration.get_solo()

    if not component_var.is_registration_attempt_allowed:
        audit_log.info(
            "component_pre_registration_skip",
            pre_registration_status=component_var.pre_registration_status,
            registration_attempts=submission.registration_attempts,
            max_number_of_attempts=config.registration_attempt_limit,
        )
        return

    component_var.pre_registration_status = ComponentPreRegistrationStatuses.in_progress
    component_var.save(update_fields=["pre_registration_status"])

    try:
        result = formio_registry.apply_pre_registration_hook(_component, submission)
    except Exception as exc:
        audit_log.warning("component_pre_registration_failure", exc_info=exc)
        component_var.pre_registration_status = ComponentPreRegistrationStatuses.failed
        component_var.pre_registration_result = {"traceback": traceback.format_exc()}
    else:
        audit_log.info("component_pre_registration_success")
        component_var.pre_registration_status = ComponentPreRegistrationStatuses.success
        component_var.pre_registration_result = result

    component_var.save(
        update_fields=["pre_registration_status", "pre_registration_result"]
    )


@app.task(bind=True, base=QueueOnce)
def execute_component_pre_registration_group(task, submission_id: int) -> None:
    # FIXME: doesn't work with data/components inside edit grids...
    submission = Submission.objects.get(id=submission_id)

    check_submission_logic(submission, evaluate_all_rules=True)

    # We need to access the configuration and submission variables after running
    # check_submission_logic, as check_submission_logic mutates them.
    formio_config = submission.formio_config
    submission_data = submission.variables_state.get_data(include_unsaved=True)

    # Only include visible components
    task_group = group(
        execute_component_pre_registration.si(
            submission_id=submission_id,
            component=dump_to_legacy(component),
        )
        for component in formio_config
        if formio_registry.has_pre_registration_hook(component)
        and not formio_config.is_hidden(component.key, values=submission_data)
    )

    task.replace(task_group)


@app.task(base=QueueOnce)
def process_component_pre_registration(submission_id: int) -> None:
    submission: Submission = Submission.objects.get(id=submission_id)

    if submission.submissionvaluevariable_set.filter(
        pre_registration_status=ComponentPreRegistrationStatuses.failed
    ).exists():
        submission.needs_on_completion_retry = True
        submission.save(update_fields=["needs_on_completion_retry"])
