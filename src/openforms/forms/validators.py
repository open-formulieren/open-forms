from __future__ import annotations

from typing import TYPE_CHECKING

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from openforms.formio.typing import FormioConfiguration
from openforms.formio.variables import get_configuration_template_syntax_errors

if TYPE_CHECKING:
    from openforms.forms.models import FormDefinition


def validate_not_deleted(form):
    if form._is_deleted:
        raise ValidationError(
            _("Form is deleted."),
            code="invalid",
        )


def validate_form_definition_is_reusable(
    form_definition: FormDefinition,
    new_value: bool | None = None,
) -> None:
    """
    Validate the integrity of the ``is_reusable`` flag.

    ``is_reusable`` can only be switched from true to false if the form definition is used in less than
    two distinct forms.
    """
    new_value = new_value if new_value is not None else form_definition.is_reusable
    if new_value is False and form_definition.used_in.count() > 1:
        raise ValidationError(
            {
                "is_reusable": _(
                    "This form definition cannot be marked as 'not-reusable' as it is used in multiple existing forms."
                ),
            }
        )


def validate_template_expressions(configuration: FormioConfiguration) -> None:
    """
    Validate that any template expressions in supported properties are correct.

    This runs syntax validation on template fragments inside Formio configuration
    objects.
    """
    errors = get_configuration_template_syntax_errors(configuration)
    if not errors:
        return

    location_error_template = _(', at location "{location}"')
    error_template = _(
        'The component "{label}" (with key "{key}"{location}) has a problem in '
        'the field "{property}": there are template syntax errors in the expression.'
    )
    error_details: list[ValidationError] = []
    for error in errors:
        location = error.parents_representation
        error_message = error_template.format(
            label=error.label,
            key=error.key,
            location=location_error_template.format(location=location)
            if location
            else "",
            property=error.property_name,
        )
        error_details.append(
            ValidationError(
                error_message,
                code="invalid-template-syntax",
            )
        )

    raise ValidationError(error_details)
