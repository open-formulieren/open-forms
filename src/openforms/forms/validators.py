from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from django.core.exceptions import ValidationError
from django.utils.text import get_text_list
from django.utils.translation import gettext_lazy as _

import msgspec

from formio import AnyComponent, InvalidFormioTree
from formio.tree import get_duplicates
from openforms.formio.service import get_branch_representation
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
    try:
        errors = get_configuration_template_syntax_errors(configuration["components"])
    # tree structure needs to be valid before we can do anything meaningful
    except InvalidFormioTree:
        return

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
            ValidationError(error_message, code="invalid-template-syntax")
        )

    raise ValidationError(error_details)


def validate_no_duplicate_keys(configuration: FormioConfiguration) -> None:
    components = msgspec.convert(
        configuration["components"], type=Sequence[AnyComponent]
    )
    duplicates = get_duplicates(components)
    errors = [
        _('"{duplicate_key}" (in {paths})').format(
            duplicate_key=duplicate_key,
            paths=", ".join([get_branch_representation(branch) for branch in branches]),
        )
        for duplicate_key, branches in duplicates.items()
    ]
    if errors:
        raise ValidationError(
            _("Detected duplicate keys in configuration: {errors}").format(
                errors=get_text_list(errors, ", ")
            )
        )
