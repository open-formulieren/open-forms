from collections import Counter, defaultdict
from collections.abc import Mapping, MutableMapping, Sequence
from functools import partial
from typing import TypedDict
from uuid import UUID

from django.db import transaction
from django.utils.text import get_text_list
from django.utils.translation import gettext, gettext_lazy as _

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field, extend_schema_serializer
from json_logic.meta import JSONLogicExpression, Operation
from rest_framework import serializers
from rest_framework.exceptions import ErrorDetail, ValidationError
from rest_framework.reverse import reverse

from openforms.appointments.api.serializers import AppointmentOptionsSerializer
from openforms.config.models import Theme
from openforms.contrib.haal_centraal.api.serializers import (
    BRPPersonenRequestOptionsSerializer,
)
from openforms.contrib.haal_centraal.models import BRPPersonenRequestOptions
from openforms.emails.api.serializers import ConfirmationEmailTemplateSerializer
from openforms.emails.models import ConfirmationEmailTemplate
from openforms.formio.service import (
    DuplicateKeyError,
    FormioConfigurationWrapper,
    get_branch_representation,
)
from openforms.formio.typing import Component
from openforms.forms.models.form_authentication_backend import FormAuthenticationBackend
from openforms.prefill.contrib.customer_interactions.constants import (
    PLUGIN_IDENTIFIER as COMMUNICATION_PREFERENCES_PLUGIN_IDENTIFIER,
)
from openforms.prefill.service import default_register as prefill_register
from openforms.products.models import Product
from openforms.translations.api.serializers import ModelTranslationsSerializer
from openforms.typing import StrOrPromise
from openforms.variables.constants import FormVariableSources
from openforms.variables.models import ServiceFetchConfiguration
from openforms.variables.service import get_static_variables

from ....api.serializers.form import (
    FormAuthenticationBackendSerializer,
    FormRegistrationBackendSerializer,
    HelpCalloutPageSerializer,
    HelpDialogSerializer,
    SubmissionsRemovalOptionsSerializer,
)
from ....constants import FormTypeChoices, SubmissionAllowedChoices
from ....logic_analysis import CyclesDetected
from ....models import (
    Category,
    Form,
    FormDefinition,
    FormLogic,
    FormRegistrationBackend,
    FormStep,
    FormVariable,
)
from ....tasks import run_formio_config_diagnostics
from ...validators import RequireAppointmentsPlugin, validate_trigger_values
from ..typing import (
    FormLogicData,
    FormStepData,
    FormValidatedData,
    FormVariableData,
)
from ..validation import (
    ActionsErrors,
    parse_and_validate_logic_actions,
    validate_price_variable,
)
from .form_step import FormStepSerializer
from .logic_rules import FormLogicSerializer
from .payment import FormPaymentSerializer
from .variables import FormVariableSerializer


class RuleErrors(TypedDict):
    """
    Validation errors for a single logic rule.
    """

    actions: ActionsErrors


type RulesErrors = MutableMapping[int, RuleErrors]
"""
Mapping of rule errors for the collection of rules, keyed by rule index.
"""


@extend_schema_serializer(component_name="FormV3Serializer")
class FormSerializer(serializers.ModelSerializer):
    product = serializers.SlugRelatedField(
        required=False,
        allow_null=True,
        queryset=Product.objects.all(),
        slug_field="uuid",
    )
    category = serializers.SlugRelatedField(
        required=False,
        allow_null=True,
        queryset=Category.objects.all(),
        slug_field="uuid",
    )
    theme = serializers.SlugRelatedField(
        required=False,
        allow_null=True,
        queryset=Theme.objects.all(),
        slug_field="uuid",
    )

    steps = FormStepSerializer(many=True, required=True, source="formstep_set")
    variables = FormVariableSerializer(
        many=True, source="formvariable_set", required=False
    )
    logic_rules = FormLogicSerializer(many=True, required=False, source="formlogic_set")

    payment = FormPaymentSerializer(required=False, source="*")

    appointment_options = AppointmentOptionsSerializer(
        source="*",
        required=False,
        allow_null=True,
    )

    confirmation_email_template = ConfirmationEmailTemplateSerializer(
        required=False, allow_null=True
    )

    is_deleted = serializers.BooleanField(source="_is_deleted", required=False)
    submissions_removal_options = SubmissionsRemovalOptionsSerializer(
        source="*", required=False
    )

    translations = ModelTranslationsSerializer()

    auth_backends = FormAuthenticationBackendSerializer(many=True, required=False)
    auto_login_authentication_backend = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text=_(
            "The authentication backend to which the user will be automatically "
            "redirected upon starting the form. The chosen backend must be present in "
            "`auth_backends`"
        ),
    )
    registration_backends = FormRegistrationBackendSerializer(many=True, required=False)
    brp_personen_request_options = BRPPersonenRequestOptionsSerializer(
        label=_("BRP personen request options"),
        required=False,
        allow_null=True,
        help_text=_(
            "Form-specific parameters to use when making requests to BRP Personen "
            "APIs, e.g. during prefill."
        ),
    )

    help_callout_page = HelpCalloutPageSerializer(
        source="*", required=False, allow_null=True
    )

    help_dialog = HelpDialogSerializer(
        source="*",
        required=False,
        allow_null=False,
        label=_("Help dialog configuration"),
        help_text=_(
            "When the nested content field is not empty, the SDK should render help "
            "controls to assist the user filling out the form."
        ),
    )

    url = serializers.SerializerMethodField()

    _nested_fields = (
        "confirmation_email_template",
        "auth_backends",
        "formstep_set",
        "formvariable_set",
        "formlogic_set",
        "registration_backends",
        "brp_personen_request_options",
    )

    form_definition_configurations: dict[UUID, FormioConfigurationWrapper]

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = Form
        fields = (
            "url",
            "uuid",
            "internal_name",
            "internal_remarks",
            "login_required",
            "auth_backends",
            "auto_login_authentication_backend",
            "translation_enabled",
            "registration_backends",
            "variables",
            "payment",
            "price_variable_key",
            "appointment_options",
            "product",
            "slug",
            "type",
            "category",
            "theme",
            "steps",
            "logic_rules",
            "show_progress_indicator",
            "show_summary_progress",
            "maintenance_mode",
            "active",
            "activate_on",
            "deactivate_on",
            "is_deleted",
            "submission_confirmation_template",
            "introduction_page_content",
            "explanation_template",
            "submission_allowed",
            "submission_limit",
            "submission_counter",
            "suspension_allowed",
            "ask_privacy_consent",
            "ask_statement_of_truth",
            "submissions_removal_options",
            "confirmation_email_template",
            "send_confirmation_email",
            "display_main_website_link",
            "include_confirmation_page_content_in_pdf",
            "translations",
            "brp_personen_request_options",
            "help_callout_page",
            "help_dialog",
            "show_product_details",
        )
        extra_kwargs = {
            "uuid": {  # retrieved from the context passed through from the view
                "read_only": True,
            },
            "type": {"validators": [RequireAppointmentsPlugin()]},
        }

    @extend_schema_field(OpenApiTypes.URI)
    def get_url(self, obj: Form) -> str:
        return reverse(
            "api:form-detail",
            kwargs={"uuid_or_slug": obj.uuid},
            request=self.context.get("request"),
        )

    def _validate_actions(self, form: Form, rule_data: Sequence[FormLogicData]):
        form_variables = {var.key: var for var in form.formvariable_set.all()}
        step_slug_uuid_mapping: Mapping[str, UUID] = dict(
            form.formstep_set.values_list("slug", "uuid")
        )
        rule_errors: RulesErrors = {}

        _total_configuration_wrapper: FormioConfigurationWrapper | None = None

        def _find_component(key: str) -> Component | None:
            """
            Find the component with key ``key`` in any of the form steps.
            """
            nonlocal _total_configuration_wrapper

            if _total_configuration_wrapper is None:
                _total_configuration_wrapper = FormioConfigurationWrapper(
                    {"components": []}
                )
                for form_step in form.formstep_set.select_related("form_definition"):
                    assert isinstance(form_step.form_definition, FormDefinition)
                    _total_configuration_wrapper += (
                        form_step.form_definition.configuration_wrapper
                    )

            if key in _total_configuration_wrapper:
                return _total_configuration_wrapper[key]

            return None

        for index, rule in enumerate(rule_data):
            # at this point, the shape of the actions has been validated, but their semantic
            # meaning hasn't yet
            if rule_action_errors := parse_and_validate_logic_actions(
                rule["actions"],
                form_type=FormTypeChoices(form.type),
                find_component=_find_component,
                form_variables=form_variables,
                step_slug_uuid_mapping=step_slug_uuid_mapping,
            ):
                rule_errors[index] = {"actions": rule_action_errors}

        if rule_errors:
            raise ValidationError({"logic_rules": rule_errors})  # pyright:ignore[reportArgumentType]

    def _validate_and_process_logic_rules(
        self,
        form: Form,
        logic_rules_raw: list[FormLogicData],
    ) -> None:
        errors: defaultdict[str, list[ErrorDetail]] = defaultdict(list)

        # validate that the triggers make sense for the involved data types
        form_variables = {var.key: var for var in form.formvariable_set.all()}
        for index, rule in enumerate(logic_rules_raw):
            if rule.get("is_advanced"):
                continue
            expression = rule["json_logic_trigger"]

            trigger = JSONLogicExpression.from_expression(expression).as_tree()  # pyright: ignore[reportArgumentType]
            assert isinstance(trigger, Operation)

            try:
                validate_trigger_values(trigger, form_variables, "json_logic_trigger")
            except serializers.ValidationError as exc:
                assert isinstance(exc.detail, dict)
                for key, value in exc.detail.items():
                    name = f"logic_rules.{index}.{key}"
                    assert isinstance(value, ErrorDetail)
                    errors[name].append(value)

        # save the rule data as-is and call the form method to perform logic analysis
        form.formlogic_set.all().delete()
        FormLogic.objects.bulk_create(
            [FormLogic(**rule, form=form) for rule in logic_rules_raw]
        )

        try:
            form.apply_logic_analysis()
        except CyclesDetected as exc:
            msg = _("Rule contains cycles through variable(s): {variables}.")
            for cycle in exc.cycles:
                # Sort to get consistent order in the error message (rules of a cycle do
                # not have a start or end, so the order in which they are processed is
                # not always consistent).
                var_keys = ", ".join(sorted(cycle.variables))
                for rule in sorted(cycle.rules, key=lambda r: r.order):
                    errors[f"{rule.order}.json_logic_trigger"].append(
                        ErrorDetail(
                            msg.format(variables=var_keys), code="cycles-detected"
                        )
                    )

        if errors:
            raise serializers.ValidationError(errors)

    @transaction.atomic()
    def create(self, validated_data: FormValidatedData) -> Form:
        instance = super().create(
            {k: v for k, v in validated_data.items() if k not in self._nested_fields}
        )

        # 1. confirmation email template
        confirmation_email_template = validated_data.get("confirmation_email_template")
        ConfirmationEmailTemplate.objects.set_for_form(
            form=instance, data=confirmation_email_template
        )

        form_step_data = validated_data["formstep_set"]
        # fmt:off
        form_definitions = (
            FormDefinition.objects
            .select_for_update(nowait=True)
            .filter(uuid__in=(step_data["form_definition"]["uuid"] for step_data in form_step_data))
        )
        # fmt:on
        len(form_definitions)  # Evaluate the queryset to acquire the locks.

        # 2. form definitions/steps
        form_definitions_created: dict[UUID, FormDefinition] = {}
        form_steps: list[FormStep] = []
        for index, step_data in enumerate(form_step_data):
            form_definition_data = step_data["form_definition"]
            form_definition, _ = form_definitions.update_or_create(
                uuid=form_definition_data["uuid"],
                defaults={k: v for k, v in form_definition_data.items() if k != "uuid"},
            )
            transaction.on_commit(
                partial(
                    run_formio_config_diagnostics, form_definition_id=form_definition.pk
                )
            )
            form_definitions_created[form_definition_data["uuid"]] = form_definition
            form_steps.append(
                FormStep(
                    **{
                        **step_data,
                        "form_definition": form_definition,
                        "form": instance,
                        "order": index,
                    }
                )
            )

        form_steps = FormStep.objects.bulk_create(form_steps)

        # These calls are required to create the corresponding component form variables
        # from the form definitions.
        for form_definition in form_definitions_created.values():
            FormVariable.objects.synchronize_for(form_definition)

        # 3. auth backends
        auth_backends = validated_data.get("auth_backends", [])
        FormAuthenticationBackend.objects.bulk_create(
            FormAuthenticationBackend(form=instance, **backend)
            for backend in auth_backends
        )

        # 4. registration backends
        registration_backends = validated_data.get("registration_backends", [])
        FormRegistrationBackend.objects.bulk_create(
            FormRegistrationBackend(form=instance, **backend)
            for backend in registration_backends
        )

        #  5. form variables
        form_variables_data = validated_data.get("formvariable_set", [])
        form_variables: list[FormVariable] = []
        for variable_data in form_variables_data:
            service_fetch_configuration = None
            if service_configuration_data := variable_data.pop(
                "service_fetch_configuration", None
            ):
                service_fetch_configuration_id = service_configuration_data.pop(
                    "id", None
                )
                service_fetch_configuration, __ = (
                    ServiceFetchConfiguration.objects.update_or_create(
                        id=service_fetch_configuration_id,
                        defaults=service_configuration_data,
                    )
                )

            variable_kwargs = dict(variable_data)
            form_variable = FormVariable(
                form=instance,
                service_fetch_configuration=service_fetch_configuration,
                **variable_kwargs,
            )
            form_variable.check_data_type_and_initial_value()
            form_variables.append(form_variable)
        FormVariable.objects.bulk_create(form_variables)

        # 6. logic rules
        logic_rules_raw: list[FormLogicData] = validated_data.get("formlogic_set", [])

        if logic_rules_raw:
            # We have to do these steps in the create method instead of the ideal/proper
            # choice to do that inside the validate method. The form instance is important
            # to have been created at the time that we do these validations, as the related
            # nested fields are needed (have to be saved and available to access). Adding
            # that to the validate method would require a huge refactor as a lot of our
            # current implementation depends on the (saved) form instance.
            self._validate_actions(instance, logic_rules_raw)
            self._validate_and_process_logic_rules(instance, logic_rules_raw)

        # 7. Advanced configuration
        if (
            options := validated_data.get("brp_personen_request_options", None)
        ) is not None:
            BRPPersonenRequestOptions.objects.create(form=instance, **options)

        # 8. Validate price variable - needs to have the form definitions and associated
        #    form variables saved for the reference lookup.
        validate_price_variable(instance)

        return instance

    @transaction.atomic()
    def update(self, instance: Form, validated_data: FormValidatedData) -> Form:
        instance = super().update(
            instance,
            {k: v for k, v in validated_data.items() if k not in self._nested_fields},
        )

        # 1. confirmation email template
        confirmation_email_template = validated_data.get(
            "confirmation_email_template", None
        )
        ConfirmationEmailTemplate.objects.set_for_form(
            form=instance, data=confirmation_email_template
        )

        # 2. form definitions/steps
        assigned_steps: list[FormStep] = []
        form_step_data = validated_data["formstep_set"]
        # fmt:off
        form_definitions = (
            FormDefinition.objects
            .select_for_update(nowait=True)
            .filter(uuid__in=(step_data["form_definition"]["uuid"] for step_data in form_step_data))
        )
        # fmt:on
        len(form_definitions)  # Evaluate the queryset to acquire the locks.
        form_definitions_created: dict[UUID, FormDefinition] = {}
        for index, step_data in enumerate(form_step_data):
            form_definition_data = step_data["form_definition"]
            form_definition, _ = form_definitions.update_or_create(
                uuid=form_definition_data["uuid"],
                defaults={k: v for k, v in form_definition_data.items() if k != "uuid"},
            )
            transaction.on_commit(
                partial(
                    run_formio_config_diagnostics, form_definition_id=form_definition.pk
                )
            )
            form_definitions_created[form_definition.uuid] = form_definition

            step = FormStep(  # TODO: use update_or_create (nice to have)
                **{**step_data, "form_definition": form_definition},
                order=index,
                form=instance,
            )
            assigned_steps.append(step)

        # Remove the form steps that are not part of the request along with their
        # form definitions when applicable.
        steps_to_delete = instance.formstep_set.exclude(
            pk__in=(step.pk for step in assigned_steps)
        )
        form_definitions_to_delete = [
            step.form_definition.pk
            for step in steps_to_delete
            if not step.form_definition.is_reusable
            and step.form_definition.uuid not in form_definitions_created
        ]
        # Use query manager delete methods to bypass model defined `delete` methods.
        steps_to_delete.delete()
        FormDefinition.objects.filter(pk__in=form_definitions_to_delete).delete()

        # Generate form steps after deleting existings steps, to allow correct calculation of
        # the `order` field.
        for step in sorted(assigned_steps, key=lambda step: step.order):
            step.save()

        # These calls are required to create the corresponding component form variables
        # from the form definitions.
        for form_definition in form_definitions_created.values():
            FormVariable.objects.synchronize_for(form_definition)

        # 3. auth backends
        auth_backends = validated_data.get("auth_backends", None)
        if auth_backends is not None:
            instance.auth_backends.all().delete()
            FormAuthenticationBackend.objects.bulk_create(
                FormAuthenticationBackend(form=instance, **backend)
                for backend in auth_backends
            )

        # 4. registration backends
        registration_backends = validated_data.get("registration_backends", None)
        if registration_backends is not None:
            instance.registration_backends.all().delete()
            FormRegistrationBackend.objects.bulk_create(
                FormRegistrationBackend(form=instance, **backend)
                for backend in registration_backends
            )

        # 5. form variables
        form_variables_data = validated_data.get("formvariable_set", [])
        form_variables: list[FormVariable] = []
        for variable_data in form_variables_data:
            service_fetch_configuration = None
            if service_configuration_data := variable_data.pop(
                "service_fetch_configuration", None
            ):
                service_fetch_configuration_id = service_configuration_data.pop(
                    "id", None
                )
                service_fetch_configuration, __ = (
                    ServiceFetchConfiguration.objects.update_or_create(
                        id=service_fetch_configuration_id,
                        defaults=service_configuration_data,
                    )
                )

            variable_kwargs = dict(variable_data)
            form_variable = FormVariable(
                form=instance,
                service_fetch_configuration=service_fetch_configuration,
                **variable_kwargs,
            )
            form_variable.check_data_type_and_initial_value()
            form_variables.append(form_variable)
        # Remove the stale variables that were not part of the request.
        instance.formvariable_set.exclude(source=FormVariableSources.component).delete()
        FormVariable.objects.bulk_create(form_variables)

        # 6. logic rules
        if instance.type != FormTypeChoices.appointment:
            logic_rules_raw = validated_data.get("formlogic_set", [])
            # We have to do these steps in the create method instead of the ideal/proper
            # choice to do that inside the validate method. The form instance is important
            # to have been created at the time that we do these validations, as the related
            # nested fields are needed (have to be saved and available to access). Adding
            # that to the validate method would require a huge refactor as a lot of our
            # current implementation depends on the (saved) form instance.
            self._validate_actions(instance, logic_rules_raw)
            self._validate_and_process_logic_rules(instance, logic_rules_raw)

        # 7. Advanced configuration
        if (
            options := validated_data.get("brp_personen_request_options", None)
        ) is not None:
            BRPPersonenRequestOptions.objects.update_or_create(
                form=instance, defaults=options
            )

        # 8. Validate price variable - needs to have the form definitions and associated
        #    form variables saved for the reference lookup.
        validate_price_variable(instance)

        return instance

    def validate_steps(self, value: list[FormStepData]) -> list[FormStepData]:
        # # Step 1: the first step cannot be marked not-applicable
        if value and value[0].get("is_applicable") is False:
            error = ErrorDetail(
                gettext("First form step must be applicable."),
                code="invalid",
            )
            raise serializers.ValidationError({"0": {"is_applicable": error}})

        # Step 2: Validate form definitions are unique across all steps.
        unique_fd_uuids = {step["form_definition"]["uuid"] for step in value}
        if len(unique_fd_uuids) < len(value):
            raise serializers.ValidationError(
                _("Non-unique form step - form definition duplicate(s) detected.")
            )

        # Step 3: Validate that the form definitions don't have duplicate component keys.
        configurations: dict[UUID, FormioConfigurationWrapper] = {
            step["form_definition"]["uuid"]: FormioConfigurationWrapper(
                step["form_definition"]["configuration"], validate_unique_keys=True
            )
            for step in value
        }
        # Required for the variable validation.
        self.form_definition_configurations = configurations

        all_keys: list[str] = []
        for form_definition, configuration in configurations.items():
            try:
                for component in configuration:
                    all_keys.append(component["key"])
            except DuplicateKeyError as exc:
                error_message = _(
                    "Duplicate component key detected in form definition {form_definition}."
                ).format(form_definition=form_definition)
                raise ValidationError(error_message) from exc

        # Check the counter to find duplicates.
        errors: list[StrOrPromise] = []
        for component_key, count in Counter(all_keys).items():
            if count < 2:  # no duplicates
                continue

            # Find all the places where it occurs to produce a human readable error
            # message.
            readable_paths: list[str] = []
            for configuration in configurations.values():
                if component_key not in configuration:
                    continue
                branch = configuration.get_branch(component_key)
                readable_path = get_branch_representation(branch)
                readable_paths.append(readable_path)

            error_message = _('"{duplicate_key}" (in {paths})').format(
                duplicate_key=component_key, paths=", ".join(readable_paths)
            )
            errors.append(error_message)

        if errors:
            raise serializers.ValidationError(
                _("Detected duplicate keys in configuration: {errors}").format(
                    errors=get_text_list(errors, ", ")
                )
            )

        return value

    def validate_variables(
        self, value: list[FormVariableData]
    ) -> list[FormVariableData]:
        duplicated_keys = []
        for key, count in Counter(variable["key"] for variable in value).items():
            if count < 2:  # no duplicates
                continue
            duplicated_keys.append(key)
        if duplicated_keys:
            raise serializers.ValidationError(
                _("The following variable keys are not unique: {keys}").format(
                    keys=", ".join(sorted(duplicated_keys))
                ),
                code="unique",
            )
        return value

    def validate_variable_profile_options(
        self,
        index: int,
        variable_data: FormVariableData,
        errors: dict[str, list[ErrorDetail]],
        existing_profile_form_vars: list[str],
    ) -> None:
        # at this point, the shape of variables has been validated, including the
        # prefill options serializer

        prefill_plugin = variable_data.get("prefill_plugin") or ""
        prefill_options = variable_data.get("prefill_options") or {}
        if prefill_plugin != COMMUNICATION_PREFERENCES_PLUGIN_IDENTIFIER:
            return

        if not (
            variable_key := prefill_options.get("profile_form_variable")
        ):  # pragma: no cover
            return

        component: Component | None = None
        for form_configuration in self.form_definition_configurations.values():
            if variable_key not in form_configuration:
                continue
            component = form_configuration[variable_key]
            break
        else:
            error_message = ErrorDetail(
                f"Unknown component key '{variable_key}' specified for profile form variable",
                code="invalid",
            )
            errors[f"variables.{index}"].append(error_message)

        if component and component["type"] != "customerProfile":
            error_message = ErrorDetail(
                gettext(
                    "Only variables of 'profile' components are allowed as "
                    "profile form variable."
                ),
                code="invalid",
            )
            errors[f"variables.{index}"].append(error_message)

        if variable_key in existing_profile_form_vars:
            error_message = ErrorDetail(
                gettext(
                    "This profile form variable is already used in another "
                    "communication preferences prefill plugin."
                ),
                code="unique",
            )
            errors[f"variables.{index}"].append(error_message)

        existing_profile_form_vars.append(variable_key)

    def validate_variable_prefill_data(
        self, index: int, attrs: FormVariableData, errors: dict[str, list[ErrorDetail]]
    ) -> None:
        prefill_plugin = attrs.get("prefill_plugin") or ""
        prefill_attribute = attrs.get("prefill_attribute") or ""
        prefill_options = attrs.get("prefill_options")

        if prefill_plugin and prefill_options and prefill_attribute:
            error_message = ErrorDetail(
                _(  # pyright: ignore[reportArgumentType]
                    "Prefill plugin, attribute and options can not be specified at the same time."
                ),
                code="invalid",
            )
            errors[f"variables.{index}"].append(error_message)

        if (prefill_plugin and not (prefill_attribute or prefill_options)) or (
            not prefill_plugin and (prefill_attribute or prefill_options)
        ):
            error_message = ErrorDetail(
                _(  # pyright: ignore[reportArgumentType]
                    "Prefill plugin must be specified with either prefill attribute or prefill options."
                ),
                code="invalid",
            )
            errors[f"variables.{index}"].append(error_message)

        if prefill_plugin and prefill_options:
            plugin = prefill_register[prefill_plugin]
            serializer = plugin.options(data=prefill_options)
            if not serializer.is_valid():
                for field, field_errors in serializer.errors.items():
                    errors[f"variables.{index}.prefill_options.{field}"] = field_errors

    def validate_variable_data(self, attrs: FormValidatedData) -> None:
        if not (variables_data := attrs.get("formvariable_set", [])):
            return

        static_keys = [item.key for item in get_static_variables()]
        component_keys = [
            component["key"]
            for configuration in self.form_definition_configurations.values()
            for component in configuration
        ]
        existing_profile_form_vars: list[str] = []
        errors: dict[str, list[ErrorDetail]] = defaultdict(list)
        variables: list[FormVariableData] = []
        for index, variable_data in enumerate(variables_data):
            # To have a smooth transition in the front-end from v2 to v3, only user-defined
            # variables will be processed/saved from the request. Component variable
            # are automagically created/updated when the form gets saved.
            if variable_data["source"] == FormVariableSources.component:
                continue

            if variable_data["key"] in static_keys:
                error_message = ErrorDetail(
                    (
                        "The variable key cannot be equal to any of the "
                        "following static variable keys: {static_keys}."
                    ).format(static_keys=", ".join(static_keys)),
                    code="unique",
                )
                errors[f"variables.{index}"].append(error_message)
            elif variable_data["key"] in component_keys:
                error_message = ErrorDetail(
                    (
                        "The variable key cannot be equal to any of the "
                        "following component variable keys: {component_keys}."
                    ).format(component_keys=", ".join(component_keys)),
                    code="unique",
                )
                errors[f"variables.{index}"].append(error_message)

            self.validate_variable_prefill_data(index, variable_data, errors)
            self.validate_variable_profile_options(
                index, variable_data, errors, existing_profile_form_vars
            )

            variables.append(variable_data)

        if errors:
            raise ValidationError(errors)

        attrs["formvariable_set"] = variables

    def validate_amount_of_steps(self, attrs: FormValidatedData) -> None:
        # validate is called multiple times because of the nested serializer fields.
        # For example ModelTranslationsSerializer is calling it 2 times (current amount
        # of languages) but at this point the attrs contain only the related data (child).
        # Fixing/updating ModelTranslationsSerializer can be tricky (it's used a lot in
        # the project), so that's why we do the check here.
        steps = attrs.get("formstep_set")
        form_type = attrs.get("type")
        if steps is None and form_type is None:
            return

        num_steps = len(steps)
        match form_type:
            # regular form should have at least one step
            case FormTypeChoices.regular if num_steps == 0:
                raise serializers.ValidationError(
                    _("At least one form step is required in a regular form.")
                )
            # appointment form should not have any steps
            case FormTypeChoices.appointment if num_steps > 0:
                raise serializers.ValidationError(
                    _("Form steps are not allowed in an appointment form.")
                )
            # single step form should have exactly one step
            case FormTypeChoices.single_step if num_steps != 1:
                raise serializers.ValidationError(
                    _("Exactly one form step is required in a single step form.")
                )

    def validate_auto_login_backend(self, attrs: FormValidatedData):
        auth_backends = attrs.get("auth_backends", [])
        auto_login_backend = attrs.get("auto_login_authentication_backend")
        if not auto_login_backend:
            return

        # If an auto login backend is supplied, it must be present in `auth_backends`
        if auto_login_backend and not any(
            auth_backend["backend"] == auto_login_backend
            for auth_backend in auth_backends
        ):
            raise serializers.ValidationError(
                {
                    "auto_login_authentication_backend": ErrorDetail(
                        gettext(
                            "The `auto_login_authentication_backend` must be one of "
                            "the selected backends from `auth_backends`"
                        ),
                        code="invalid",
                    )
                }
            )

    def validate_single_step_form_type(self, attrs: FormValidatedData) -> None:
        # at this point we already know that the form type is that of a single step and
        # validate_amount_of_steps validated that there is only one form step present
        form_step = attrs["formstep_set"][0]
        authentication_error_msg = _("Single step forms do not support authentication.")

        # login required inside step
        if form_step["form_definition"].get("login_required"):
            raise serializers.ValidationError(authentication_error_msg)

        # submission allowance
        if attrs.get("submission_allowed") != SubmissionAllowedChoices.yes:
            raise serializers.ValidationError(
                _("Submission must always be allowed in single step forms.")
            )

        # authentication backends
        if attrs.get("auth_backends"):
            raise serializers.ValidationError(authentication_error_msg)

    def validate(self, attrs: FormValidatedData) -> FormValidatedData:
        self.validate_amount_of_steps(attrs)
        # validate variables after validation of the form definitions were ran
        self.validate_variable_data(attrs)
        self.validate_auto_login_backend(attrs)

        # single step form type validations
        match attrs.get("type"):
            case FormTypeChoices.appointment:
                if attrs.get("formlogic_set"):
                    raise serializers.ValidationError(
                        {
                            "logic_rules": ErrorDetail(
                                gettext("Appointment forms cannot have logic rules."),
                                code="invalid",
                            )
                        }
                    )
            case FormTypeChoices.single_step:
                self.validate_single_step_form_type(attrs)

        return attrs

    def save(self, **kwargs):
        instance = super().save(**kwargs, uuid=self.context["form_uuid"])
        return instance
