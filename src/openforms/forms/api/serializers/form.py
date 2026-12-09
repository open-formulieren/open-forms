from __future__ import annotations

from typing import TYPE_CHECKING

from django.db import models, transaction
from django.utils.translation import gettext_lazy as _

from drf_spectacular.plumbing import build_array_type
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema_field
from rest_framework import serializers
from rest_framework.exceptions import ErrorDetail, ValidationError

from csp_post_processor.drf.fields import CSPPostProcessedHTMLField
from openforms.api.fields import Base64ImageField
from openforms.api.serializers import PublicFieldsSerializerMixin
from openforms.api.utils import (
    get_from_serializer_data_or_instance,
    underscore_to_camel,
)
from openforms.appointments.api.serializers import AppointmentOptionsSerializer
from openforms.authentication.api.fields import LoginOptionsReadOnlyField
from openforms.authentication.registry import register as auth_register
from openforms.config.api.constants import STATEMENT_CHECKBOX_SCHEMA
from openforms.config.api.fields import (
    GlobalConfigurationCSPPostProcessedHTMLField,
    GlobalConfigurationImageField,
)
from openforms.config.models import GlobalConfiguration, Theme
from openforms.contrib.haal_centraal.api.serializers import (
    BRPPersonenRequestOptionsSerializer,
)
from openforms.contrib.haal_centraal.models import BRPPersonenRequestOptions
from openforms.emails.api.serializers import ConfirmationEmailTemplateSerializer
from openforms.emails.models import ConfirmationEmailTemplate
from openforms.formio.typing import Component
from openforms.payments.api.fields import PaymentOptionsReadOnlyField
from openforms.payments.registry import register as payment_register
from openforms.plugins.constants import UNIQUE_ID_MAX_LENGTH
from openforms.products.models import Product
from openforms.registrations.registry import register as registration_register
from openforms.registrations.service import plugin_allows_json_schema_generation
from openforms.translations.api.serializers import ModelTranslationsSerializer
from openforms.typing import RegistrationBackendKey

from ...constants import HelpCalloutPageDisplayChoices, StatementCheckboxChoices
from ...import_export.constants import (
    AdditionalFormConfigurationOptions,
    FormConfigurationOptions,
)
from ...models import Category, Form, FormAuthenticationBackend, FormRegistrationBackend
from ..validators import RequireAppointmentsPlugin
from .button_text import ButtonTextSerializer
from .form_step import MinimalFormStepSerializer

if TYPE_CHECKING:
    from ...import_export.service import FormExportOptions


class SubmissionsRemovalOptionsSerializer(serializers.ModelSerializer):
    class Meta:
        model = Form
        fields = (
            "successful_submissions_removal_limit",
            "successful_submissions_removal_method",
            "incomplete_submissions_removal_limit",
            "incomplete_submissions_removal_method",
            "errored_submissions_removal_limit",
            "errored_submissions_removal_method",
            "all_submissions_removal_limit",
        )


class FormLiteralsSerializer(serializers.Serializer):
    previous_text = ButtonTextSerializer(raw_field="previous_text", required=False)
    begin_text = ButtonTextSerializer(raw_field="begin_text", required=False)
    change_text = ButtonTextSerializer(raw_field="change_text", required=False)
    confirm_text = ButtonTextSerializer(raw_field="confirm_text", required=False)


class FormAuthenticationBackendSerializer(serializers.ModelSerializer):
    options = serializers.JSONField(
        label=_("authentication backend options"), allow_null=True, required=False
    )

    class Meta:
        model = FormAuthenticationBackend
        fields = ("backend", "options")

    def validate(self, attrs):
        plugin = auth_register[attrs["backend"]]

        if not plugin.configuration_options:
            return attrs

        options = get_from_serializer_data_or_instance("options", attrs, self)
        serializer = plugin.configuration_options(
            data=options, context=self.context, required=False, allow_null=True
        )
        if not serializer.is_valid():
            raise serializers.ValidationError({"options": serializer.errors})
        # serializer does some normalization, so make sure to update the data
        attrs["options"] = serializer.data
        return attrs


class FormRegistrationBackendSerializer(serializers.ModelSerializer):
    options = serializers.DictField(label=_("registration backend options"))

    class Meta:
        model = FormRegistrationBackend
        fields = [
            "key",
            "name",
            "backend",
            "options",
        ]

    def get_fields(self):
        # set backend choices at runtime
        fields = super().get_fields()
        fields["backend"].choices = registration_register.get_choices()
        return fields

    def validate(self, attrs):
        # validate config options with selected plugin
        if "backend" not in attrs:
            # performing nested PATCH
            return attrs
        plugin = registration_register[attrs["backend"]]

        if not plugin.configuration_options:  # unicorn case
            return attrs  # pragma: nocover

        serializer = plugin.configuration_options(
            data=attrs["options"], context=self.context
        )
        try:
            serializer.is_valid(raise_exception=True)
        except serializers.ValidationError as e:
            detail = {"options": e.detail}
            raise serializers.ValidationError(detail) from e
        # serializer does some normalization, so make sure to update the data
        attrs["options"] = serializer.data
        return attrs


class HelpCalloutPageSerializer(serializers.Serializer):
    display = serializers.ChoiceField(
        source="help_callout_page_display",
        label=_("Help callout page display"),
        help_text=_("When to display the help callout page."),
        choices=HelpCalloutPageDisplayChoices.choices,
    )
    content = GlobalConfigurationCSPPostProcessedHTMLField(
        source="help_callout_page_content",
        label=_("Help callout page content"),
        help_text=_(
            "Content for the help callout page, fetched from the global configuration."
        ),
        read_only=True,
    )
    image = GlobalConfigurationImageField(
        source="help_callout_page_image",
        label=_("Help callout page image"),
        help_text=_(
            "Image for the help callout page, fetched from the global configuration."
        ),
        read_only=True,
    )


class HelpDialogSerializer(serializers.Serializer):
    content = CSPPostProcessedHTMLField(
        source="help_dialog_content",
        read_only=True,
        label=_("Content"),
        help_text=_(
            "Content displayed in the dialog/modal when the users clicks the help "
            "icon on a step. Leave blank to disable this functionality."
        ),
    )
    image = Base64ImageField(
        source="help_dialog_image",
        required=False,
        allow_null=True,  # null to clear the field
        allow_empty_file=True,
        label=_("Optional image"),
        help_text=_(
            "The image shown below the content in the help dialog. If no help "
            "content is configured, this has no effect. When uploading an image, "
            "make sure to base64-encode the binary data."
        ),
    )

    # translations are tracked via the top-level serializer `translations` field

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = Form
        fields = ("content", "image")


class NestedProductSerializer(serializers.ModelSerializer):
    """
    Expose the product reference and additional metadata directly to the frontend.
    """

    url = serializers.HyperlinkedIdentityField(
        view_name="api:product-detail", lookup_field="uuid"
    )

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = Product
        fields = ("url", "product_source")

    def get_fields(self):
        fields = super().get_fields()
        # also required for writing, this makes it show up in the docs
        fields["url"].read_only = False
        return fields


@extend_schema_field(NestedProductSerializer)
class NestedProductField(serializers.HyperlinkedRelatedField):
    def __init__(self, **kwargs):
        kwargs["view_name"] = "api:product-detail"
        kwargs["lookup_field"] = "uuid"
        kwargs["queryset"] = Product.objects.all()
        super().__init__(**kwargs)

    def use_pk_only_optimization(self):
        return False

    def to_representation(self, value):  # pyright: ignore[reportIncompatibleMethodOverride]
        return NestedProductSerializer(value, context=self.context).data

    def to_internal_value(self, data):
        if not isinstance(data, dict):
            self.fail("incorrect_type", data_type=type(data).__name__)
        if not (url := data.get("url")):
            raise serializers.ValidationError({"url": _("This field is required.")})
        try:
            return super().to_internal_value(url)
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({"url": exc.detail})


class FormSerializer(PublicFieldsSerializerMixin, serializers.ModelSerializer[Form]):
    """
    Represent a single `Form` definition.

    Contains all the relevant metadata and configuration from the form design. Form
    renderers should use this as starting point.

    Note that this schema is used for both non-admin users filling out forms and
    admin users designing forms. The fields that are only relevant for admin users are:
    {admin_fields}.
    """

    steps = MinimalFormStepSerializer(many=True, read_only=True, source="formstep_set")

    login_options = LoginOptionsReadOnlyField()
    cosign_login_options = LoginOptionsReadOnlyField(is_for_cosign=True)
    cosign_has_link_in_email = serializers.SerializerMethodField(
        label=_("cosign request has links in email"),
        help_text=_(
            "Indicates whether deep links are included in the cosign request emails "
            "or not."
        ),
    )
    auto_login_authentication_backend = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text=_(
            "The authentication backend to which the user will be automatically "
            "redirected upon starting the form. The chosen backend must be present in "
            "`auth_backends`"
        ),
    )

    category = serializers.HyperlinkedRelatedField(
        label=_("category"),
        queryset=Category.objects.all(),
        required=False,
        allow_null=True,
        view_name="api:categories-detail",
        lookup_field="uuid",
        help_text=_("URL to the category in the Open Forms API"),
    )
    theme = serializers.HyperlinkedRelatedField(
        label=_("theme"),
        queryset=Theme.objects.all(),
        required=False,
        allow_null=True,
        view_name="api:themes-detail",
        lookup_field="uuid",
        help_text=_("URL to the theme in the Open Forms API"),
    )
    product = NestedProductField(
        label=_("product"),
        help_text=_("Product related information inside an object."),
        required=False,
        allow_null=True,
    )
    payment_backend = serializers.ChoiceField(
        choices=[],
        required=False,
        default="",
    )
    payment_backend_options = serializers.DictField(
        label=_("payment backend options"),
        required=False,
        allow_null=True,
    )
    payment_options = PaymentOptionsReadOnlyField()

    appointment_options = AppointmentOptionsSerializer(
        source="*",
        required=False,
        allow_null=True,
    )

    literals = FormLiteralsSerializer(source="*", required=False)
    submissions_removal_options = SubmissionsRemovalOptionsSerializer(
        source="*", required=False
    )
    confirmation_email_template = ConfirmationEmailTemplateSerializer(
        required=False, allow_null=True
    )
    is_deleted = serializers.BooleanField(source="_is_deleted", required=False)
    required_fields_with_asterisk = serializers.SerializerMethodField(read_only=True)
    resume_link_lifetime = serializers.SerializerMethodField(
        label=_("Resume link lifetime"),
        read_only=True,
        help_text=_("The number of days that the resume link is valid for."),
    )
    communication_preferences_portal_url = serializers.SerializerMethodField(
        read_only=True
    )
    hide_non_applicable_steps = serializers.SerializerMethodField(read_only=True)
    submission_report_download_link_title = serializers.SerializerMethodField()
    submission_statements_configuration = serializers.SerializerMethodField(
        label=_("submission statements configuration"),
        help_text=_(
            "A list of statements that need to be accepted by the user before they "
            "can submit a form. Returns a list of formio component definitions, all "
            "of type 'checkbox'."
        ),
    )
    submission_limit_reached = serializers.SerializerMethodField()
    brp_personen_request_options = BRPPersonenRequestOptionsSerializer(
        required=False, allow_null=True
    )

    translations = ModelTranslationsSerializer()

    registration_backends = FormRegistrationBackendSerializer(many=True, required=False)
    auth_backends = FormAuthenticationBackendSerializer(many=True, required=False)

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
    show_product_details = serializers.SerializerMethodField(
        read_only=True,
        label=_("Show product details on the form"),
        help_text=_(
            "When enabled, the product details (name and information/content) will be "
            "shown on the start page of the form."
        ),
    )

    class Meta:
        model = Form
        fields = (
            "uuid",
            "name",
            "internal_name",
            "internal_remarks",
            "login_required",
            "translation_enabled",
            "registration_backends",
            "auth_backends",
            "login_options",
            "auto_login_authentication_backend",
            "payment_required",
            "payment_backend",
            "payment_backend_options",
            "payment_options",
            "price_variable_key",
            "appointment_options",
            "literals",
            "product",
            "slug",
            "url",
            "type",
            "category",
            "theme",
            "steps",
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
            "submission_limit_reached",
            "suspension_allowed",
            "ask_privacy_consent",
            "ask_statement_of_truth",
            "submissions_removal_options",
            "confirmation_email_template",
            "send_confirmation_email",
            "display_main_website_link",
            "include_confirmation_page_content_in_pdf",
            "required_fields_with_asterisk",
            "communication_preferences_portal_url",
            "translations",
            "resume_link_lifetime",
            "hide_non_applicable_steps",
            "cosign_login_options",
            "cosign_has_link_in_email",
            "submission_statements_configuration",
            "submission_report_download_link_title",
            "brp_personen_request_options",
            "help_callout_page",
            "help_dialog",
            "show_product_details",
        )
        # allowlist for anonymous users
        public_fields = (
            "uuid",
            "name",
            "introduction_page_content",
            "explanation_template",
            "login_required",
            "auto_login_authentication_backend",
            "login_options",
            "payment_required",
            "payment_options",
            "literals",
            "slug",
            "type",
            "url",
            "steps",
            "show_progress_indicator",
            "show_summary_progress",
            "maintenance_mode",
            "translation_enabled",
            "active",
            "required_fields_with_asterisk",
            "communication_preferences_portal_url",
            "submission_allowed",
            "submission_limit_reached",
            "suspension_allowed",
            "send_confirmation_email",
            "appointment_options",
            "resume_link_lifetime",
            "hide_non_applicable_steps",
            "cosign_login_options",
            "cosign_has_link_in_email",
            "submission_statements_configuration",
            "submission_report_download_link_title",
            "help_callout_page",
            "help_dialog",
            "show_product_details",
        )
        extra_kwargs = {
            "uuid": {
                "read_only": True,
            },
            "url": {
                "view_name": "api:form-detail",
                "lookup_field": "uuid",
                "lookup_url_kwarg": "uuid_or_slug",
            },
            "type": {"validators": [RequireAppointmentsPlugin()]},
        }

    @transaction.atomic()
    def create(self, validated_data):
        confirmation_email_template = validated_data.pop(
            "confirmation_email_template", None
        )
        brp_personen_request_options = validated_data.pop(
            "brp_personen_request_options", None
        )
        registration_backends = validated_data.pop("registration_backends", [])
        auth_backends = validated_data.pop("auth_backends", [])
        product = validated_data.pop("product", None)

        instance = super().create(validated_data)
        ConfirmationEmailTemplate.objects.set_for_form(
            form=instance, data=confirmation_email_template
        )
        if brp_personen_request_options is not None:
            BRPPersonenRequestOptions.objects.create(
                form=instance, **brp_personen_request_options
            )
        FormRegistrationBackend.objects.bulk_create(
            FormRegistrationBackend(form=instance, **backend)
            for backend in registration_backends
        )
        FormAuthenticationBackend.objects.bulk_create(
            FormAuthenticationBackend(form=instance, **backend)
            for backend in auth_backends
        )

        # this is needed because this serializer is used for writing too by our new
        # import-export functionality
        if product:
            instance.product = product
            instance.save()

        return instance

    @transaction.atomic()
    def update(self, instance, validated_data):
        confirmation_email_template = validated_data.pop(
            "confirmation_email_template", None
        )
        brp_personen_request_options = validated_data.pop(
            "brp_personen_request_options", None
        )
        registration_backends = validated_data.pop("registration_backends", None)
        auth_backends = validated_data.pop("auth_backends", None)
        product = validated_data.pop("product", None)

        instance = super().update(instance, validated_data)
        ConfirmationEmailTemplate.objects.set_for_form(
            form=instance, data=confirmation_email_template
        )
        if brp_personen_request_options is not None:
            BRPPersonenRequestOptions.objects.update_or_create(
                form=instance, defaults=brp_personen_request_options
            )
        if registration_backends is not None:
            instance.registration_backends.all().delete()
            FormRegistrationBackend.objects.bulk_create(
                FormRegistrationBackend(form=instance, **backend)
                for backend in registration_backends
            )
        if auth_backends is not None:
            instance.auth_backends.all().delete()
            FormAuthenticationBackend.objects.bulk_create(
                FormAuthenticationBackend(form=instance, **backend_config)
                for backend_config in auth_backends
            )

        # this is needed because this serializer is used for writing too by our new
        # import-export functionality
        if product:
            instance.product = product
            instance.save()

        return instance

    def get_fields(self):
        fields = super().get_fields()
        # lazy set choices
        if "payment_backend" in fields:
            fields["payment_backend"].choices = [
                ("", "")
            ] + payment_register.get_choices()

        return fields

    def validate(self, attrs):
        super().validate(attrs)

        self.validate_backend_options(
            attrs, "payment_backend", "payment_backend_options", payment_register
        )
        self.validate_auto_login_backend(attrs)

        return attrs

    def validate_backend_options(self, attrs, backend_field, options_field, registry):
        plugin_id = get_from_serializer_data_or_instance(
            backend_field, data=attrs, serializer=self
        )
        options = get_from_serializer_data_or_instance(
            options_field, data=attrs, serializer=self
        )
        if not plugin_id:
            return
        plugin = registry[plugin_id]
        if not plugin.configuration_options:
            return

        serializer = plugin.configuration_options(data=options)
        try:
            serializer.is_valid(raise_exception=True)
        except serializers.ValidationError as e:
            # wrap detail in dict so we can attach it to the field
            # DRF will create the .invalidParams with a dotted path to nested fields
            # like registrationBackends.0.options.toEmails.0 if the first email was invalid
            detail = {options_field: e.detail}
            raise serializers.ValidationError(detail) from e
        # serializer does some normalization, so make sure to update the data
        attrs[options_field] = serializer.data

    def validate_auto_login_backend(self, attrs):
        field_name = "auto_login_authentication_backend"

        auto_login_backend = get_from_serializer_data_or_instance(
            field_name, attrs, self
        )
        auth_backends = get_from_serializer_data_or_instance(
            "auth_backends", attrs, self
        )
        if isinstance(auth_backends, models.Manager):
            auth_backends = auth_backends.values()

        # If an auto login backend is supplied, it must be present in
        # `auth_backends`
        if auto_login_backend and not any(
            auth_backend["backend"] == auto_login_backend
            for auth_backend in auth_backends
        ):
            raise serializers.ValidationError(
                {
                    field_name: ErrorDetail(
                        _(
                            "The `auto_login_authentication_backend` must be one of "
                            "the selected backends from `auth_backends`"
                        ),
                        code="invalid",
                    )
                }
            )

    def get_required_fields_with_asterisk(self, obj) -> bool:
        config = GlobalConfiguration.get_solo()
        return config.form_display_required_with_asterisk

    def get_communication_preferences_portal_url(self, obj) -> str:
        config = GlobalConfiguration.get_solo()
        return config.communication_preferences_portal_url

    def get_hide_non_applicable_steps(self, obj) -> bool:
        config = GlobalConfiguration.get_solo()
        return config.hide_non_applicable_steps

    def get_submission_report_download_link_title(self, obj) -> str:
        config = GlobalConfiguration.get_solo()
        return config.submission_report_download_link_title

    def get_resume_link_lifetime(self, obj) -> int:
        config = GlobalConfiguration.get_solo()
        lifetime = (
            obj.incomplete_submissions_removal_limit
            or config.incomplete_submissions_removal_limit
        )
        lifetime_all = (
            obj.all_submissions_removal_limit or config.all_submissions_removal_limit
        )
        lifetime = min(lifetime, lifetime_all)

        return lifetime

    @extend_schema_field(field=build_array_type(STATEMENT_CHECKBOX_SCHEMA))
    def get_submission_statements_configuration(self, obj: Form) -> list[Component]:
        config = GlobalConfiguration.get_solo()

        ask_privacy_consent = (
            obj.ask_privacy_consent == StatementCheckboxChoices.required
            or (
                obj.ask_privacy_consent == StatementCheckboxChoices.global_setting
                and config.ask_privacy_consent
            )
        )
        ask_statement_of_truth = (
            obj.ask_statement_of_truth == StatementCheckboxChoices.required
            or (
                obj.ask_statement_of_truth == StatementCheckboxChoices.global_setting
                and config.ask_statement_of_truth
            )
        )

        # TODO Generalise to configurable declarations
        privacy_policy_checkbox = Component(
            key="privacyPolicyAccepted",
            label=config.render_privacy_policy_label(),
            validate={"required": ask_privacy_consent},
            type="checkbox",
        )
        truth_declaration_checkbox = Component(
            key="statementOfTruthAccepted",
            label=config.statement_of_truth_label,
            validate={"required": ask_statement_of_truth},
            type="checkbox",
        )

        return [privacy_policy_checkbox, truth_declaration_checkbox]

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_cosign_has_link_in_email(self, obj: Form) -> bool:
        config = GlobalConfiguration.get_solo()
        return config.cosign_request_template_has_link

    def get_submission_limit_reached(self, obj: Form) -> bool:
        return obj.submissions_limit_reached

    def get_show_product_details(self, obj: Form) -> bool:
        # can't show any product details if there's no product
        if not obj.product_id:
            return False
        return obj.show_product_details


FormSerializer.__doc__ = FormSerializer.__doc__.format(
    admin_fields=", ".join(
        [f"`{field}`" for field in FormSerializer._get_admin_field_names()]
    )
)


class FormAPIExportRequestSerializer(serializers.Serializer):
    remove_sensitive_content = serializers.BooleanField(
        required=False,
        help_text=_(
            "Whether sensative form configuration should be anonymized during exporting."
        ),
        default=True,
    )
    form_configuration = serializers.MultipleChoiceField(
        required=False,
        choices=FormConfigurationOptions.choices,
        help_text=_(
            "Which form configuration should be included in the export file content."
        ),
        default=[option.value for option in FormConfigurationOptions],
    )
    additional_form_configuration = serializers.MultipleChoiceField(
        required=False,
        choices=AdditionalFormConfigurationOptions.choices,
        help_text=_(
            "Which additional form configuration should be included in the export file content."
        ),
        default=[],
    )

    def as_export_options(self) -> FormExportOptions:
        from ...import_export.service import FormExportOptions

        return FormExportOptions(
            remove_sensitive_content=self.validated_data["remove_sensitive_content"],
            form_configuration=self.validated_data["form_configuration"],
            additional_form_configuration=self.validated_data[
                "additional_form_configuration"
            ],
        )


class FormAPIImportRequestSerializer(serializers.Serializer):
    file = serializers.FileField(
        help_text=_("The file that contains the form, form definitions and form steps.")
    )
    form_configuration = serializers.MultipleChoiceField(
        choices=FormConfigurationOptions.choices,
        help_text=_(
            "Which form configuration should be included in the export file content."
        ),
        required=False,
    )
    additional_form_configuration = serializers.MultipleChoiceField(
        required=False,
        choices=AdditionalFormConfigurationOptions.choices,
        help_text=_(
            "Which additional form configuration should be included in the export file "
            "content."
        ),
    )
    theme = serializers.SlugRelatedField(
        required=False,
        allow_null=True,
        queryset=Theme.objects.all(),
        help_text=_("Which theme should be used for the imported forms."),
        slug_field="uuid",
    )
    category = serializers.SlugRelatedField(
        required=False,
        allow_null=True,
        queryset=Category.objects.all(),
        help_text=_("Which category should be applied to the imported forms."),
        slug_field="uuid",
    )


class FormImportResponseSerializer(serializers.Serializer):
    uuid = serializers.UUIDField(help_text=_("The uuid of the imported form."))


class FormJsonSchemaOptionsSerializer(serializers.Serializer):
    registration_backend_key: RegistrationBackendKey = serializers.CharField(
        label=_("Registration backend key"),
        max_length=50,
        help_text=_("The registration backend key for which to generate the schema."),
        required=True,
        allow_null=False,
    )
    backend = serializers.CharField(
        label=_("Registration backend identifier"),
        max_length=UNIQUE_ID_MAX_LENGTH,
        read_only=True,
    )
    options = serializers.JSONField(
        label=_("Registration backend options"),
        read_only=True,
    )

    def validate_registration_backend_key(self, value):
        form = self.context["form"]

        # Note that a backend is unique by its key for each form
        try:
            backend = form.registration_backends.get(key=value)
        except FormRegistrationBackend.DoesNotExist as exc:
            raise ValidationError(
                _("Backend with key '{key}' does not exist for form '{form}'").format(
                    key=value, form=form
                )
            ) from exc

        plugin = registration_register[backend.backend]
        options_serializer = plugin.configuration_options(
            data=backend.options,
            context={"validate_business_logic": False},
        )
        # the options are expected to be valid since the form must be saved before you
        # can call this endpoint
        options_serializer.is_valid(raise_exception=True)
        backend_options = options_serializer.validated_data
        if not plugin_allows_json_schema_generation(backend.backend, backend_options):
            raise ValidationError(
                _(
                    "Backend with id '{backend}' does not allow JSON schema generation"
                ).format(backend=backend.backend)
            )

        self.context["_backend"] = {
            "plugin": backend.backend,
            "options": backend_options,
        }

        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)

        _backend = self.context["_backend"]
        attrs["backend"] = _backend["plugin"]
        attrs["options"] = _backend["options"]

        return attrs

    @classmethod
    def as_openapi_params(cls):
        instance = cls()
        field = instance.fields["registration_backend_key"]
        return [
            OpenApiParameter(
                underscore_to_camel(str(field.field_name)),
                OpenApiTypes.STR,
                description=str(field.help_text),
            )
        ]


class FormProductDetailsSerializer(serializers.Serializer):
    name = serializers.CharField(
        read_only=True,
        help_text=_("The local or external product's name."),
    )
    content = CSPPostProcessedHTMLField(
        read_only=True,
        help_text=_(
            "The local or external product's details. In case of external we fetch "
            "the content from the external source (which can contain HTML too)."
        ),
    )
