from __future__ import annotations

from typing import TYPE_CHECKING

import msgspec
import structlog

from .base_component import Conditional
from .components import AnyComponent, Columns, CosignV1, SoftRequiredErrors
from .typing import ComponentValue

if TYPE_CHECKING:
    from .datastructures import FormioConfig, FormioData

logger = structlog.stdlib.get_logger(__name__)


def get_conditional(component: AnyComponent) -> Conditional | None:
    """
    Get the "simple conditional" logic for this component.

    Also known as the "frontend logic", the conditional marks the component it's
    attached to as visible or hidden depending on wether a reference component has a
    particular value or not.

    :return: ``None`` if the conditional is not configured or is incomplete.
    """
    match component:
        # these don't support conditionals at all
        case Columns() | SoftRequiredErrors() | CosignV1():
            return None
        case _:
            conditional: Conditional | None | msgspec.UnsetType = component.conditional

    if not conditional:
        return None

    # test that the conditional is properly configured
    show = conditional.show
    when = conditional.when
    eq = conditional.eq
    if any([show is None, when in ["", None], eq is None]):
        return None

    return conditional


def is_hidden(component: AnyComponent, data: FormioData, config: FormioConfig) -> bool:
    """
    Determine whether the component is hidden by checking the conditional and "hidden"
    property (optional).

    :param component: Component to check.
    :param data: Data context required for the trigger component value.
    :param config: Configuration context to look up the trigger component.
    :return: Whether the component is hidden.
    """
    conditional = get_conditional(component)

    # if there's no conditional/dynamic behaviour, look at the 'hidden' attribute
    if conditional is None:
        match component:
            case SoftRequiredErrors():
                return False
            case _:
                return component.hidden

    # the assertion cases must be filtered out by ``get_conditional`` and result in
    # "there is no conditional specified"
    assert conditional.when is not None
    assert conditional.show is not None

    # our function asks the inverse of 'show'
    hidden = not conditional.show
    trigger_component_key = conditional.when
    compare_value = conditional.eq

    # Our renderer defaults to an empty string when the value is nullish. There's a
    # note that this may need revision later becauese it's a left-over formio.js
    # relic.
    trigger_component_value: ComponentValue = (
        v if (v := data.get(trigger_component_key, None)) is not None else ""
    )

    # Be resilient on the component key lookup
    # TODO: configuration validation must enforce that triggers point to valid
    # components. Possibly we can run problem detection scripts for this?
    trigger_component_value: ComponentValue
    if (trigger_component_key := str(conditional.when)) in config:
        trigger_component = config[trigger_component_key]
        triggered = trigger_component.matches_value(
            reference=compare_value, own=trigger_component_value
        )
    else:
        # FIXME: this works by coincidence, but will break for selectboxes and file
        # components. This code branch shouldn't even exists at all.
        logger.warning(
            "component_reference_not_found",
            referenced_component=trigger_component_key,
            referring_component=component.key,
        )
        triggered = trigger_component_value == compare_value

    return hidden if triggered else not hidden
