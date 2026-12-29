from __future__ import annotations

import re
from collections.abc import Collection, MutableMapping
from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import TYPE_CHECKING

from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.db.models.constraints import CheckConstraint
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.functional import cached_property, empty
from django.utils.translation import gettext_lazy as _

import structlog

from formio.typing import MutableComponentValue
from openforms.formio.service import (
    FormioData,
    get_component_data_subtype,
    get_component_datatype,
    get_component_empty_value,
    iter_components,
    normalize_value_for_component,
    resolve_template,
)
from openforms.formio.typing import Component
from openforms.forms.models.form_variable import FormVariable
from openforms.typing import (
    JSONEncodable,
    JSONSerializable,
    JSONValue,
    VariableValue,
)
from openforms.utils.date import format_date_value, parse_datetime, parse_time
from openforms.variables.constants import FormVariableDataTypes, FormVariableSources
from openforms.variables.service import VariablesRegistry, get_static_variables

from ...config.models import GlobalConfiguration
from ..constants import ComponentPreRegistrationStatuses, SubmissionValueVariableSources
from .submission import Submission

if TYPE_CHECKING:
    from .submission_step import SubmissionStep


logger = structlog.stdlib.get_logger(__name__)


class ValueEncoder(DjangoJSONEncoder):
    def default(self, obj: JSONEncodable | JSONSerializable) -> JSONEncodable:
        to_json = getattr(obj, "__json__", None)
        return to_json() if callable(to_json) else super().default(obj)


@dataclass
class SubmissionValueVariablesState:
    submission: Submission
    _variables: dict[str, SubmissionValueVariable] | None = field(
        init=False, default=None
    )
    _static_data: dict[str, MutableComponentValue] | None = field(
        init=False, default=None
    )
    _static_variables: dict[str, SubmissionValueVariable] | None = field(
        init=False, default=None
    )

    @property
    def variables(self) -> dict[str, SubmissionValueVariable]:
        if not self._variables:
            self._variables = self.collect_variables()
        return self._variables

    @property
    def saved_variables(self) -> dict[str, SubmissionValueVariable]:
        return {
            variable_key: variable
            for variable_key, variable in self.variables.items()
            if variable.pk
        }

    @property
    def user_defined_variables(self) -> dict[str, SubmissionValueVariable]:
        return {
            variable.key: variable
            for variable in self.variables.values()
            if variable.form_variable
            and variable.form_variable.source == FormVariableSources.user_defined
        }

    @property
    def prefilled_variables(self) -> dict[str, SubmissionValueVariable]:
        return {
            variable.key: variable
            for variable in self.variables.values()
            if variable.is_initially_prefilled
        }

    @property
    def static_variables(self) -> dict[str, SubmissionValueVariable]:
        if self._static_variables is not None:
            return self._static_variables

        self._static_variables = {
            variable.key: SubmissionValueVariable(
                submission=self.submission,
                key=variable.key,
                value=variable.initial_value,
                data_type=variable.data_type,
            )
            for variable in get_static_variables(submission=self.submission)
        }
        return self._static_variables

    @property
    def component_variables(self) -> dict[str, SubmissionValueVariable]:
        return {
            variable.key: variable
            for variable in self.variables.values()
            if variable.form_variable
            and variable.form_variable.source == FormVariableSources.component
        }

    def get_data(
        self,
        *,
        submission_step: SubmissionStep | None = None,
        include_unsaved=False,
        include_static_variables=False,
        is_confirmation_email=False,
    ) -> FormioData:
        """Return the values of the variables from the submission (step) in a
        ``FormioData`` instance.

        .. warning::

            ``FormioData`` supports nested-key access ("foo.bar"), which means you
            should NOT iterate over the values using ``FormioData.items()``, but rather
            get the value using ``FormioData.get(key)``. See the docstring of
            ``FormioData`` for more details.

        :param submission_step: Submission step. If passed, only variables in this step
          will be returned.
        :param include_unsaved: Whether to include unsaved variables.
        :param include_static_variables: Whether to include static variables.
        :param is_confirmation_email: Whether to include static variables with
               'exclude_from_confirmation_email' = True property.
        """

        if submission_step:
            variables = self.get_variables_in_submission_step(
                submission_step, include_unsaved
            )
        else:
            variables = self.variables if include_unsaved else self.saved_variables

        data = FormioData()
        for variable in variables.values():
            if variable.source != SubmissionValueVariableSources.sensitive_data_cleaner:
                data[variable.key] = variable.to_python()

        if include_static_variables:
            data.update(
                self.get_static_data(is_confirmation_email=is_confirmation_email)
            )

        return data

    def get_prefilled_data(self) -> FormioData:
        """Return the values of prefilled variables in a ``FormioData`` instance."""
        data = {
            variable_key: variable.to_python()
            for variable_key, variable in self.prefilled_variables.items()
        }
        return FormioData(data)

    def get_variables_in_submission_step(
        self,
        submission_step: SubmissionStep,
        include_unsaved=True,
    ) -> dict[str, SubmissionValueVariable]:
        configuration_wrapper = (
            submission_step.form_step.form_definition.configuration_wrapper
        )
        keys_in_step = list(configuration_wrapper.component_map.keys())

        variables = self.variables
        if not include_unsaved:
            variables = self.saved_variables

        return {
            variable_key: variable
            for variable_key, variable in variables.items()
            if variable.key in keys_in_step
        }

    def collect_variables(self) -> dict[str, SubmissionValueVariable]:
        # leverage the (already populated) submission state to get access to form
        # steps and form definitions
        submission_state = self.submission.load_execution_state()
        form_definition_map = {
            form_step.form_definition.id: form_step.form_definition
            for form_step in submission_state.form_steps
        }

        # Build a collection of all form variables
        all_form_variables = {
            form_variable.key: form_variable
            for form_variable in self.submission.form.formvariable_set.all()
        }
        # optimize the access from form_variable.form_definition using the already
        # existing map, saving a `select_related` call on data we (probably) already
        # have
        for form_variable in all_form_variables.values():
            if not (form_def_id := form_variable.form_definition_id):
                continue
            form_variable.form_definition = form_definition_map[form_def_id]

        # now retrieve the persisted variables from the submission - avoiding select_related
        # calls since we already have the relevant data
        all_submission_variables = {
            submission_value_variables.key: submission_value_variables
            for submission_value_variables in self.submission.submissionvaluevariable_set.all()
        }
        # do the join by `key`, which is unique across the form
        for variable_key, submission_value_variable in all_submission_variables.items():
            if variable_key not in all_form_variables:
                continue
            submission_value_variable.form_variable = all_form_variables[variable_key]

        # Make a collection of all variable data. This is used when resolving templates
        # in the initial values of variables.
        data_for_evaluation = FormioData()
        for variable in all_form_variables.values():
            if variable.source == SubmissionValueVariableSources.sensitive_data_cleaner:
                continue

            # If we already have submitted data for this variable, use that. Otherwise,
            # use its default value.
            if variable.key in all_submission_variables:
                submitted_variable = all_submission_variables[variable.key]
                data_for_evaluation[variable.key] = submitted_variable.to_python()
            else:
                data_for_evaluation[variable.key] = variable.initial_value

        data_for_evaluation.update(self.get_static_data())

        # finally, add in the unsaved variables from default values
        for variable_key, form_variable in all_form_variables.items():
            # if the key exists from the saved values in the DB, do nothing
            if variable_key in all_submission_variables:
                continue

            configuration = {}
            initial_value = form_variable.get_initial_value()
            if form_variable.source == FormVariableSources.component:
                configuration = form_variable.form_definition.configuration_wrapper[
                    variable_key
                ]
                if initial_value is not None:
                    # Resolve any templates used in the initial value
                    initial_value = resolve_template(initial_value, data_for_evaluation)
                else:
                    # If it does not have an initial value, make sure to set the empty
                    # component value.
                    initial_value = get_component_empty_value(configuration)

            # TODO Fill source field
            unsaved_submission_var = SubmissionValueVariable(
                submission=self.submission,
                key=variable_key,
                value=initial_value,
                is_initially_prefilled=(form_variable.prefill_plugin != ""),
                configuration=configuration,
                data_type=form_variable.data_type,
                data_subtype=form_variable.data_subtype,
            )
            unsaved_submission_var.form_variable = form_variable
            all_submission_variables[variable_key] = unsaved_submission_var

        return all_submission_variables

    def reset_variables(self, keys: Collection[str]) -> None:
        """
        Reset variables to their unsaved state.

        We want to make sure we have a submission value variable instance for all
        available form variables. So instead of removing them from the state completely,
        we set their primary key to ``None`` and reset the value to the initial value
        assigned during collecting of variables.

        :param keys: List of variable keys to reset.
        """
        for key in keys:
            variable = self.variables[key]

            # Get the original initial value from the form variable
            initial_value = variable.form_variable.get_initial_value()
            if variable.form_variable.source == FormVariableSources.component:
                configuration = (
                    variable.form_variable.form_definition.configuration_wrapper[key]
                )
                # If it does not have an initial value, make sure we get the empty
                # component value.
                if initial_value is None:
                    initial_value = get_component_empty_value(configuration)

            # Remove the primary key and reset to the original initial value.
            variable.pk = None
            variable.value = initial_value

    def _get_static_data(
        self,
        other_registry: VariablesRegistry | None = None,
        is_confirmation_email: bool = False,
    ) -> dict[str, MutableComponentValue]:
        return {
            variable.key: variable.initial_value
            for variable in get_static_variables(
                submission=self.submission,
                variables_registry=other_registry,
                is_confirmation_email=is_confirmation_email,
            )
        }

    def get_static_data(
        self,
        other_registry: VariablesRegistry | None = None,
        is_confirmation_email: bool = False,
    ) -> MutableMapping[str, MutableComponentValue]:
        # Ensure we do not accidentally cache the non-default registry
        if other_registry is not None:
            return self._get_static_data(
                other_registry=other_registry,
                is_confirmation_email=is_confirmation_email,
            )
        if self._static_data is None:
            self._static_data = self._get_static_data(
                is_confirmation_email=is_confirmation_email
            )
        assert self._static_data is not None
        return self._static_data

    def save_prefill_data(self, data: FormioData) -> None:
        """
        Save the prefill data to the database.

        Note that this method does not validate whether the data are related to
        variables that have prefill configured. This is because a configured prefill
        on one component/variable can result in other variables being prefilled as well.
        This means we have to check all variables, and not just the ones in
        ``self.prefilled_variables``.

        Component and data-type normalization will be applied before saving.
        """
        variables_to_create: list[SubmissionValueVariable] = []
        variables_to_update: list[SubmissionValueVariable] = []
        for variable in self.variables.values():
            value = data.get(variable.key, empty)
            if value is empty:
                continue

            # Apply component-specific normalization
            if variable.form_variable.source == FormVariableSources.component:
                value = normalize_value_for_component(variable.configuration, value)

            # Perform a conversion from Python/JSON -> Python -> JSON, to ensure
            # the type is valid and to normalize any date-related strings (also covers
            # user-defined variables).
            variable.value = variable.to_json(variable.to_python(value))
            variable.source = SubmissionValueVariableSources.prefill

            if variable.pk:
                variables_to_update.append(variable)
            else:
                variables_to_create.append(variable)

        SubmissionValueVariable.objects.bulk_update(
            variables_to_update, fields=["value", "source"]
        )
        SubmissionValueVariable.objects.bulk_create(variables_to_create)

    def set_values(self, data: FormioData) -> None:
        """
        Apply the values from ``data`` to the current state of the variables.

        This does NOT persist the values, it only mutates the value instances in place.
        The ``data`` structure maps variable key and (new) values to set on the
        variables in the state.

        Note: we do not perform any conversions to the native Python types here, this is
        done when fetching the data from the state using ``.get_data()``

        :param data: mapping of variable key to value.
        """
        for key, variable in self.variables.items():
            new_value = data.get(key, default=empty)
            if new_value is empty:
                continue
            variable.value = new_value


class SubmissionValueVariableManager(models.Manager):
    def bulk_create_or_update_from_data(
        self,
        data: FormioData,
        submission: Submission,
        submission_step: SubmissionStep | None = None,
        reset_missing_variables: bool = False,
    ) -> None:
        """
        Create or update variables from data.

        We collect all variables in the state, which ensures we have a
        ``SubmissionValueVariable`` instance for all form variables (either from the
        database or just in-memory). We iterate through all variables, and update the
        value with the one from ``data`` if it is present. The updated variables will be
        saved to the database, either by updating an existing entry, or creating a new
        one.

        Note that any keys present in ``data`` for which we don't have a corresponding
        variable, will be ignored, so this method cannot be used to create variables
        from arbitrary data.

        :param data: Data, can be submitted step data, or data from user-defined
          variables.
        :param submission: Submission.
        :param submission_step: Optional submission step. If passed, only variables
          related to this step will be fetched from the state.
        :param reset_missing_variables: If ``True``, all variables that were fetched
          from the state and not present in the provided ``data``, will be deleted from
          the database (if present). The variable instances in the state will be reset
          to their unsaved version (no primary key, and reset to the initial value).
        """
        state = submission.variables_state
        variables = (
            state.variables
            if submission_step is None
            else state.get_variables_in_submission_step(submission_step)
        )

        variables_to_create = []
        variables_to_update = []
        variables_keys_to_reset = []
        for key, variable in variables.items():
            try:
                variable.value = data[key]
            except KeyError:
                if reset_missing_variables:
                    # Variable exists in the database or in-memory, but not in the
                    # provided data, so we reset it.
                    variables_keys_to_reset.append(variable.key)
                continue

            if not variable.pk:
                variables_to_create.append(variable)
            else:
                variables_to_update.append(variable)

        self.bulk_create(variables_to_create)
        self.bulk_update(variables_to_update, fields=["value"])
        self.filter(submission=submission, key__in=variables_keys_to_reset).delete()

        # Variables that are deleted are not automatically updated in the state
        # (i.e. they remain present with their pk), so we have to reset them manually.
        if variables_keys_to_reset:
            state.reset_variables(keys=variables_keys_to_reset)


class SubmissionValueVariable(models.Model):
    submission = models.ForeignKey(
        to=Submission,
        verbose_name=_("submission"),
        help_text=_("The submission to which this variable value is related"),
        on_delete=models.CASCADE,
    )
    submission_id: int
    key = models.TextField(
        verbose_name=_("key"),
        help_text=_("Key of the variable"),
    )
    value = models.JSONField(
        verbose_name=_("value"),
        help_text=_("The value of the variable"),
        null=True,
        blank=True,
        encoder=ValueEncoder,
    )
    source = models.CharField(
        verbose_name=_("source"),
        help_text=_("Where variable value came from"),
        choices=SubmissionValueVariableSources.choices,
        max_length=50,
    )
    created_at = models.DateTimeField(
        verbose_name=_("created at"),
        help_text=_("The date/time at which the value of this variable was created"),
        auto_now_add=True,
    )
    modified_at = models.DateTimeField(
        verbose_name=_("modified at"),
        help_text=_("The date/time at which the value of this variable was last set"),
        null=True,
        blank=True,
        auto_now=True,
    )
    is_initially_prefilled = models.BooleanField(
        verbose_name=_("is initially prefilled"),
        help_text=_("Can this variable be prefilled at the beginning of a submission?"),
        default=False,
        null=True,
        blank=True,
    )
    # this is the component definition *as defined in the form definition configuration*
    # without any logic side effects applied to it
    configuration = models.JSONField(
        _("Form.io component configuration"),
        help_text=_("The component configuration as Form.io JSON schema"),
        blank=True,
        default=dict,
    )
    data_type = models.CharField(
        verbose_name=_("data type"),
        help_text=_("The type of the value that will be associated with this variable"),
        choices=FormVariableDataTypes.choices,
        max_length=50,
    )
    data_subtype = models.CharField(
        verbose_name=_("data subtype"),
        help_text=_(
            "This field represents the data type of the values inside the container "
            "for components that are configured as 'multiple'."
        ),
        choices=FormVariableDataTypes.choices,
        max_length=50,
        blank=True,
    )
    pre_registration_status = models.CharField(
        verbose_name=_("pre-registration status"),
        help_text=_(
            "Indication whether the pre-registration hook in the component plugin was successful."
        ),
        choices=ComponentPreRegistrationStatuses.choices,
        default=ComponentPreRegistrationStatuses.not_used,
        max_length=50,
    )
    pre_registration_result = models.JSONField(
        _("pre-registration result"),
        blank=True,
        null=True,
        help_text=_(
            "Contains data returned by the pre-registration hook of the component."
        ),
    )

    objects = SubmissionValueVariableManager()

    form_variable: FormVariable | None = None
    _is_undefined: bool | None = None

    class Meta:
        verbose_name = _("Submission value variable")
        verbose_name_plural = _("Submission values variables")
        unique_together = (("submission", "key"),)

        constraints = [
            CheckConstraint(
                check=~models.Q(
                    data_type__in=(
                        FormVariableDataTypes.partners,
                        FormVariableDataTypes.editgrid,
                        FormVariableDataTypes.children,
                    )
                ),
                name="submission_variable_data_type_is_not_subtype_exclusive",
            ),
        ]

    def __str__(self):
        return _("Submission value variable {key}").format(key=self.key)

    def save(self, *args, **kwargs):
        self.value = self.to_json(self.value)
        super().save(*args, **kwargs)

    @property
    def is_undefined(self) -> None | bool:
        return self._is_undefined

    def set_undefined(self):
        self.value = None
        self._is_undefined = True

    def to_json(
        self,
        value: VariableValue | object = empty,
        *,
        use_legacy_mode_for_datelike: bool = False,
    ) -> JSONValue:
        """
        Serialize a value into the JSON type, using the data type information.

        :param value: Variable value to serialize. If empty, ``self.value`` is used.
        :param use_legacy_mode_for_datelike: When ``true``, empty date/datetime and time
          values are emitted as empty string, ``None`` otherwise.
        """
        if value is empty:
            value = self.value

        if not self.data_subtype:
            return self._value_to_json(
                value,
                self.data_type,
                self.configuration,
                use_legacy_mode_for_datelike=use_legacy_mode_for_datelike,
            )
        else:
            assert self.data_type == FormVariableDataTypes.array
            return [
                self._value_to_json(
                    v,
                    self.data_subtype,
                    self.configuration,
                    use_legacy_mode_for_datelike=use_legacy_mode_for_datelike,
                )
                for v in value
            ]

    def _value_to_json(
        self,
        value: VariableValue,
        data_type: str,
        configuration: Component | None = None,
        *,
        use_legacy_mode_for_datelike: bool = False,
    ) -> VariableValue:
        if data_type in (
            FormVariableDataTypes.string,
            FormVariableDataTypes.boolean,
            FormVariableDataTypes.object,
            FormVariableDataTypes.int,
            FormVariableDataTypes.float,
            FormVariableDataTypes.array,
        ):
            return value

        if data_type in (
            FormVariableDataTypes.date,
            FormVariableDataTypes.time,
            FormVariableDataTypes.datetime,
        ):
            if isinstance(value, str):
                return value
            if value is None:
                return "" if use_legacy_mode_for_datelike else None
            return value.isoformat()

        if value and data_type == FormVariableDataTypes.partners:
            value["dateOfBirth"] = self._value_to_json(
                value["dateOfBirth"],
                FormVariableDataTypes.date,
                use_legacy_mode_for_datelike=False,
            )
            return value

        if value and data_type == FormVariableDataTypes.children:
            value["dateOfBirth"] = self._value_to_json(
                value["dateOfBirth"],
                FormVariableDataTypes.date,
                use_legacy_mode_for_datelike=False,
            )
            return value

        if value and data_type == FormVariableDataTypes.editgrid:
            value = FormioData(value)
            for child_component in iter_components(
                configuration, recurse_into_editgrid=False
            ):
                child_key = child_component["key"]
                if (child_value := value.get(child_key, empty)) is empty:
                    continue

                data_type = get_component_datatype(child_component)
                data_subtype = get_component_data_subtype(child_component)

                if not data_subtype:
                    value[child_key] = self._value_to_json(
                        child_value,
                        data_type,
                        child_component,
                        use_legacy_mode_for_datelike=use_legacy_mode_for_datelike,
                    )
                else:
                    assert data_type == FormVariableDataTypes.array
                    value[child_key] = [
                        self._value_to_json(
                            v,
                            data_subtype,
                            child_component,
                            use_legacy_mode_for_datelike=use_legacy_mode_for_datelike,
                        )
                        for v in child_value
                    ]

            return value.data

        return value

    def to_python(self, value: VariableValue | object = empty) -> VariableValue:
        """
        Deserialize a value into the appropriate python type, using the data type
        information.

        TODO: for dates/datetimes, we rely on our django settings for timezone
        information, however - formio submission does send the user's configured
        timezone as metadata, which we can store on the submission/submission step
        to correctly interpret the data. For the time being, this is not needed yet
        as we focus on NL first.

        :param value: JSON value to deserialize. If empty, ``self.value`` is used.
        """
        if value is empty:
            value = self.value

        if value is None:
            return None

        if not self.data_subtype:
            return self._value_to_python(value, self.data_type, self.configuration)
        else:
            assert self.data_type == FormVariableDataTypes.array
            return [
                self._value_to_python(v, self.data_subtype, self.configuration)
                for v in value
            ]

    def _value_to_python(
        self,
        value: VariableValue,
        data_type: str,
        configuration: Component | None = None,
    ) -> VariableValue:
        if value is None:
            return None

        if data_type in (
            FormVariableDataTypes.string,
            FormVariableDataTypes.boolean,
            FormVariableDataTypes.object,
            FormVariableDataTypes.int,
            FormVariableDataTypes.float,
            FormVariableDataTypes.array,
        ):
            return value

        if data_type == FormVariableDataTypes.date:
            # as of 4.1, the empty value is None and no longer the empty string, however
            # existing data may exist in the database that still has empty strings. This
            # code path can be removed 90 days after 4.1 is generally available, so that
            # would be as part of the 4.4 development cycle.
            if value == "":
                return None

            if isinstance(value, date):
                return value
            formatted_date = format_date_value(value)
            naive_date = parse_date(formatted_date)
            if naive_date is not None:
                aware_date = timezone.make_aware(datetime.combine(naive_date, time.min))
                return aware_date.date()

            maybe_naive_datetime = parse_datetime(value)
            if maybe_naive_datetime is None:
                return None

            if timezone.is_aware(maybe_naive_datetime):
                return maybe_naive_datetime.date()
            return timezone.make_aware(maybe_naive_datetime).date()

        if data_type == FormVariableDataTypes.datetime:
            # as of 4.1, the empty value is None and no longer the empty string, however
            # existing data may exist in the database that still has empty strings. This
            # code path can be removed 90 days after 4.1 is generally available, so that
            # would be as part of the 4.4 development cycle.
            if value == "":
                return None

            if isinstance(value, datetime):
                return value
            maybe_naive_datetime = parse_datetime(value)
            if maybe_naive_datetime is None:
                return None

            if timezone.is_aware(maybe_naive_datetime):
                return maybe_naive_datetime
            return timezone.make_aware(maybe_naive_datetime)

        if data_type == FormVariableDataTypes.time:
            # as of 4.1, the empty value is None and no longer the empty string, however
            # existing data may exist in the database that still has empty strings. This
            # code path can be removed 90 days after 4.1 is generally available, so that
            # would be as part of the 4.4 development cycle.
            if value == "":
                return None

            if isinstance(value, time):
                return value
            return parse_time(value)

        if value and data_type == FormVariableDataTypes.partners:
            # This is a work-around to convert the date of birth string into a date
            # object. For now, we always expect the ``dateOfBirthPrecision`` to be
            # 'date', so we cast to a date object. This might cause problems in the
            # future when we do support different precisions.
            value["dateOfBirth"] = self._value_to_python(
                value["dateOfBirth"], FormVariableDataTypes.date
            )
            return value

        if value and data_type == FormVariableDataTypes.children:
            # Similar comment as for the partners
            value["dateOfBirth"] = self._value_to_python(
                value["dateOfBirth"], FormVariableDataTypes.date
            )
            return value

        if value and data_type == FormVariableDataTypes.editgrid:
            value = FormioData(value)
            for child_component in iter_components(
                configuration, recurse_into_editgrid=False
            ):
                child_key = child_component["key"]
                if (child_value := value.get(child_key, empty)) is empty:
                    continue

                data_type = get_component_datatype(child_component)
                data_subtype = get_component_data_subtype(child_component)

                if not data_subtype:
                    value[child_key] = self._value_to_python(
                        child_value, data_type, child_component
                    )
                else:
                    assert data_type == FormVariableDataTypes.array
                    value[child_key] = [
                        self._value_to_python(v, data_subtype, child_component)
                        for v in child_value
                    ]

            return value.data

        return value

    def get_data_type(self, key: str) -> str | None:
        """
        Get the data type based on a data-access key.

        For example (valid):
         - "datetimeMultiple.0" -> "datetime"
         - "editgrid.0.textfield" -> "string"
         - "children.3.dateOfBirth -> "date"

        For example (invalid):
         - "datetimeMultiple.foo" -> None
         - "editgrid.0.nonExistingChild -> None
         - "children.invalidIndex" -> None

        .. warning:: It does not support deeply-nested data access keys at the moment,
          e.g. "editgrid.0.datetimeMultiple.0".

        :param key: The data-access key.
        :return: The data type, or `None` if the key was invalid.
        """
        if key == self.key:
            return self.data_type

        # Data type is not array -> no support for nested data access -> any key other
        # than `self.key` is not relevant.
        if self.data_type != FormVariableDataTypes.array:
            return None

        # If it doesn't start with `{self.key}.[index](.)` -> it is not relevant.
        if not re.match(rf"^{self.key}.\d+($|\.)", key):
            return None

        assert self.data_subtype is not None
        # We cannot infer anything here.
        if self.data_subtype == FormVariableDataTypes.object:
            return None

        # Try parsing it as a child data access key, e.g. "editgrid.0.textfield", by
        # stripping the parent key and index.
        key_list = key.removeprefix(f"{self.key}.").split(".", 1)
        match self.data_subtype:
            case FormVariableDataTypes.editgrid:
                child_key = key_list[1]
                for child_component in iter_components(
                    self.configuration, recurse_into_editgrid=False
                ):
                    if child_key != child_component["key"]:
                        continue
                    return get_component_datatype(child_component)
                return None
            case FormVariableDataTypes.partners | FormVariableDataTypes.children:
                child_key = key_list[1]
                match child_key:
                    case "dateOfBirth":
                        return FormVariableDataTypes.date
                    case "selected":
                        return FormVariableDataTypes.boolean
                    case "bsn" | "initials" | "affixes" | "lastName" | "firstNames":
                        return FormVariableDataTypes.string
                    case _:
                        return None
            case _:
                # For the other types, the only relevant keys are of the format
                # `{self.key}.[index]` (components with `"multiple": True`), so the key
                # list must contain a single index.
                if len(key_list) == 1:
                    return self.data_subtype
                return None

    @cached_property
    def is_registration_attempt_allowed(self) -> bool:
        config = GlobalConfiguration.get_solo()

        if self.pre_registration_status == ComponentPreRegistrationStatuses.success:
            return False

        if self.submission.registration_attempts >= config.registration_attempt_limit:
            return False

        return True
