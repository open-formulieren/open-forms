from django.utils.translation import gettext_lazy as _

from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from openforms.api.fields import RelatedFieldFromContext
from openforms.api.serializers import ListWithChildSerializer
from openforms.prefill.registry import register
from openforms.variables.api.serializers import ServiceFetchConfigurationSerializer
from openforms.variables.constants import FormVariableSources

from ...models import Form, FormDefinition, FormVariable


class FormVariableListSerializer(ListWithChildSerializer):
    # Validations at list-serializer level is no longer done during import. After import,
    # the form must be activated by saving it in the admin UI (even to schedule future
    # activation) anyway, and that triggers the validations that used to be here:
    #
    # 1. Variable keys are unique within a form
    # 2. Uniqueness of variables using the communication preferences prefill plugin.
    #    This would be odd anyway, since the UI warns about having multiple customer
    #    profile components in a form as it leads to undefined behaviour.

    bulk_create_kwargs = {
        "update_conflicts": True,
        "update_fields": (
            "name",
            "key",
            "source",
            "service_fetch_configuration",
            "prefill_plugin",
            "prefill_attribute",
            "prefill_identifier_role",
            "prefill_options",
            "data_type",
            "data_format",
            "is_sensitive_data",
            "initial_value",
        ),
        "unique_fields": ("form", "key"),
    }

    def get_child_serializer_class(self):
        return FormVariableSerializer

    def process_object(self, obj: FormVariable):
        obj.check_data_type_and_initial_value()
        return obj

    def preprocess_validated_data(self, validated_data):
        # only process not-component variables, as those are managed via the form
        # step endpoint
        return [
            item
            for item in validated_data
            if (item["source"] != FormVariableSources.component)
        ]


# TODO transform in polymorphic serializer to validate on different types of initial values?

# Performance notes: when doing stuff in bulk, every serializer is validated individually,
# meaning it does a lookup for ``form`` and ``form_definition`` for EVERY variable.
# This means that (out of the box) at least O(2*n) queries are performed, with ``n`` the
# number of component # variables, and an additional O(m) queries with ``m`` the number
# of user-defined variables.
#
# We can reduce this by not querying for the form and instead rely on the serializer
# context (the form is looked up in the viewset). We can further optimize this by
# prefetching the form definitions used in the form and put that in the serializer
# context, making it easier to lookup the values without having to do DB queries to
# validate them (and there will also be duplicate results).


class FormVariableSerializer(serializers.HyperlinkedModelSerializer):
    form = RelatedFieldFromContext(
        queryset=Form.objects.all(),
        view_name="api:form-detail",
        lookup_field="uuid",
        lookup_url_kwarg="uuid_or_slug",
        label=FormVariable._meta.get_field("form").verbose_name,
        help_text=FormVariable._meta.get_field("form").help_text,
        required=True,
        context_name="forms",
    )
    form_definition = RelatedFieldFromContext(
        queryset=FormDefinition.objects.all(),
        view_name="api:formdefinition-detail",
        lookup_field="uuid",
        lookup_url_kwarg="uuid",
        label=FormVariable._meta.get_field("form_definition").verbose_name,
        help_text=FormVariable._meta.get_field("form_definition").help_text,
        required=False,
        allow_null=True,
        context_name="form_definitions",
    )
    service_fetch_configuration = ServiceFetchConfigurationSerializer(
        required=False, allow_null=True
    )
    prefill_options = serializers.JSONField(required=False)

    class Meta:
        model = FormVariable
        list_serializer_class = FormVariableListSerializer
        fields = (
            "form",
            "form_definition",
            "name",
            "key",
            "source",
            "service_fetch_configuration",
            "prefill_plugin",
            "prefill_attribute",
            "prefill_identifier_role",
            "prefill_options",
            "data_type",
            "data_format",
            "is_sensitive_data",
            "initial_value",
        )
        # note that DRF by default generates a UniqueTogetherValidator on (form, key).
        # We removed this validator for performance reasons, as it's doing a query for
        # every variable in the bulk update call, leading to O(n) queries with ``n``
        # the amount of variables.
        # The (bulk) API endpoint(s) and this ListSerializer are responsible for
        # applying this validation on the whole collection.
        validators = []

    def validate(self, attrs):
        # only user defined variables are exported, so we can ignore component variables
        # form variables have been filtered on user defined variables since June 2022,
        # see 9be3dd52e47f036bf70a3e371f19d41ebed32d96
        if attrs.get("source") != FormVariableSources.user_defined:  # pragma: no cover
            raise NotImplementedError("Component variable imports are not supported.")

        # Check the combination of the provided prefill-attributes (see the model
        # constraints)
        prefill_plugin = attrs.get("prefill_plugin") or ""
        prefill_attribute = attrs.get("prefill_attribute") or ""
        prefill_options = attrs.get("prefill_options")

        if prefill_plugin and prefill_options and prefill_attribute:
            raise ValidationError(
                {
                    "prefill_attribute": _(
                        "Prefill plugin, attribute and options can not be specified at "
                        "the same time."
                    ),
                }
            )

        has_attribute_or_options = bool(prefill_attribute or prefill_options)
        if (prefill_plugin and not has_attribute_or_options) or (
            not prefill_plugin and has_attribute_or_options
        ):
            raise ValidationError(
                _(
                    "Prefill plugin must be specified with either prefill attribute or "
                    "prefill options."
                )
            )

        # check the specific validation options of the prefill plugin
        if prefill_plugin and prefill_options:
            plugin = register[prefill_plugin]
            serializer = plugin.options(
                data=prefill_options, context={"form": attrs["form"]}
            )
            try:
                serializer.is_valid(raise_exception=True)
            except serializers.ValidationError as e:
                detail = {"prefill_options": e.detail}
                raise serializers.ValidationError(detail) from e

        return attrs
