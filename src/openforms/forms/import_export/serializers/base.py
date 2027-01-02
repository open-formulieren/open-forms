from collections.abc import Sequence
from typing import ClassVar, NotRequired, TypedDict
from uuid import uuid4

from django.db.models import Model

from rest_framework import serializers

from ..datastructures import (
    AdditionalFormConfigurationCleanup,
    FormConfigurationCleanup,
    FormExportOptions,
    FormImportOptions,
)


class Representation(TypedDict):
    pass


class BaseExportSerializer[MT: Model, RT: Representation](serializers.Serializer):
    excluded_form_configuration_cleanup: ClassVar[
        Sequence[FormConfigurationCleanup]
    ] = ()
    """
    Clean-up functions for form configuration.

    Clean-up functions that are called when excluding the specified form configuration
    during export. These functions specify how this configuration should be removed from
    the form data.
    """
    excluded_additional_form_configuration_cleanup: ClassVar[
        Sequence[AdditionalFormConfigurationCleanup]
    ] = ()
    """
    Clean-up functions for additional form configuration.

    Clean-up functions that are called when excluding the specified additional form
    configuration during export. These functions specify how this configuration should
    be removed from the form data.
    """
    safe_export_fields: ClassVar[Sequence[str]] = ()
    """
    Fields that never contain sensitive information.

    When exporting with the option ``remove_sensitive_content=True``, only these fields
    will be exported.
    """

    def prepare_for_export(self, instance: MT) -> None:
        """
        A hook that is executed at the beginning of the export process.

        This hook can be used to prepare individual instances for export.
        """
        pass

    def to_representation(self, instance: MT) -> RT:  # pyright: ignore[reportIncompatibleMethodOverride]
        self.prepare_for_export(instance)
        from typing import cast  # noqa: TID251

        # DRF upstream types (dict[str, Any]) are not compatible with TypedDict, this is
        # a valid exception to get some grip on type safety
        representation = cast(RT, super().to_representation(instance))

        if self.export_options.remove_sensitive_content:
            representation = self.remove_sensitive_content(instance, representation)

        representation = self.remove_excluded_form_configuration(
            instance, representation
        )
        representation = self.remove_excluded_additional_form_configuration(
            instance, representation
        )

        return representation

    def remove_sensitive_content(self, instance: MT, representation: RT) -> RT:
        """
        Remove all fields that are not in the safe_export_fields list.
        """
        cleaned_representation: RT = representation.copy()
        for key in list(cleaned_representation):
            if key not in self.safe_export_fields:
                del cleaned_representation[key]
        return cleaned_representation

    def remove_excluded_form_configuration(
        self, instance: MT, representation: RT
    ) -> RT:
        options_to_keep = set(self.export_options.form_configuration)

        for config in self.excluded_form_configuration_cleanup:
            if config.option not in options_to_keep:
                config.cleanup(representation)

        return representation

    def remove_excluded_additional_form_configuration(
        self, instance: MT, representation: RT
    ) -> RT:
        options_to_keep = set(self.export_options.additional_form_configuration)

        for config in self.excluded_additional_form_configuration_cleanup:
            if config.option not in options_to_keep:
                config.cleanup(representation)

        return representation

    @property
    def export_options(self) -> FormExportOptions:
        return self.context["export_options"]


class ImportData(TypedDict):
    uuid: NotRequired[str]


class BaseImportSerializer[MT: Model, DT: ImportData](serializers.Serializer):
    excluded_form_configuration_removal: ClassVar[
        Sequence[FormConfigurationCleanup]
    ] = ()
    """
    Removal functions for form configuration.

    Removal functions that are called when excluding the specified form configuration
    during import. These functions specify how this configuration should be removed from
    the form data.
    """
    excluded_additional_form_configuration_removal: ClassVar[
        Sequence[AdditionalFormConfigurationCleanup]
    ] = ()
    """
    Removal functions for additional form configuration.

    Removal functions that are called when excluding the specified additional form
    configuration during import. These functions specify how this configuration should
    be removed from the form data.
    """

    def to_internal_value(self, data: DT) -> DT:
        data_copy = data.copy()

        self.apply_backwards_compatibility(data_copy)
        self.prepare_for_import(data_copy)

        # Apply import options for form configuration and additional form configuration
        self.remove_excluded_form_configuration(data_copy)
        self.remove_excluded_additional_form_configuration(data_copy)

        # When importing an existing instance, we should not overwrite the uuid.
        # Furthermore, some model types don't have an uuid field, so we should only set
        # the uuid if the model has the expected field.
        has_uuid_field = "uuid" in self.fields
        if not self.instance and has_uuid_field:
            data_copy["uuid"] = str(uuid4())

        return super().to_internal_value(data_copy)

    def save(self, *args, **kwargs):
        instance: MT = super().save(*args, **kwargs)

        self.after_import(instance)

        return instance

    def prepare_for_import(self, data: DT) -> None:
        """
        This hook can be used to prepare individual instances for import.

        Any backwards compatibility code should be applied through
        apply_backwards_compatibility() to keep it separated from the core import code.
        """
        pass

    def after_import(self, instance: MT) -> None:
        """
        This hook can be used to handle any post-import actions.
        """
        pass

    def apply_backwards_compatibility(self, data: DT) -> None:
        """
        This hook should be used to apply backwards compatibility fixes to the individual
        instances.
        """
        pass

    def remove_excluded_form_configuration(self, data: DT) -> None:
        options_to_keep = set(self.import_options.form_configuration)

        for config in self.excluded_form_configuration_removal:
            if config.option not in options_to_keep:
                config.cleanup(data)

    def remove_excluded_additional_form_configuration(self, data: DT) -> None:
        options_to_keep = set(self.import_options.additional_form_configuration)

        for config in self.excluded_additional_form_configuration_removal:
            if config.option not in options_to_keep:
                config.cleanup(data)

    @property
    def import_options(self) -> FormImportOptions:
        return self.context["import_options"]

    @property
    def is_restoring_previous_version(self) -> bool:
        return self.context["restoring_previous_version"]
