from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from openforms.typing import JSONObject

from .registry import register
from .typing import Column, Component, ConditionalCompareValue

if TYPE_CHECKING:
    from .datastructures import FormioConfiguration
    from .service import (
        FormioConfigurationWrapper,
        FormioData,
    )


class GetEvaluationData(Protocol):
    def __call__(self, data: FormioData) -> FormioData:
        """Get evaluation data context."""
        ...


def get_conditional(
    component: Component,
) -> tuple[bool, str, ConditionalCompareValue] | None:
    """
    Get the conditional logic for this component. Will return ``None`` if the
    conditional is not configured or complete.
    """
    conditional = component.get("conditional")
    if not conditional:
        return None

    show = conditional.get("show")
    when = conditional.get("when")
    eq = conditional.get("eq")

    if any([show in ["", None], when in ["", None], eq is None]):
        return None

    return show, when, eq


def is_hidden(
    component: Component,
    data: FormioData,
    configuration: FormioConfigurationWrapper,
) -> bool:
    """
    Determine whether the component is hidden by checking the conditional and "hidden"
    property (optional).

    :param component: Component to check.
    :param data: Data context required for the trigger component value.
    :param configuration: Configuration context required for the trigger component
      value.
    :return: Whether the component is hidden.
    """
    conditional = get_conditional(component)

    if conditional is None:
        return component.get("hidden", False)

    show, trigger_component_key, compare_value = conditional

    # Be resilient on the component key lookup
    if trigger_component_key in configuration:
        trigger_component = configuration[trigger_component_key]
    else:
        trigger_component: Component = {
            "type": "unknown",
            "key": trigger_component_key,
            "label": "unknown",
        }
    # Defaulting to an empty string when the value is nullish is what our renderer does,
    # with a note that it may need some revision later because it's a left-over formio
    # relic.
    trigger_component_value = (
        v if (v := data.get(trigger_component_key, None)) is not None else ""
    )

    triggered = register.test_conditional(
        trigger_component, trigger_component_value, compare_value
    )

    # Note that we return whether the component is hidden, not shown, so we invert the
    # return value
    return not show if triggered else show


def process_visibility(
    configuration: FormioConfiguration | Component | Column | JSONObject,
    data: FormioData,
    wrapper: FormioConfigurationWrapper,
    *,
    parent_hidden: bool = False,
    get_evaluation_data: GetEvaluationData | None = None,
    data_for_visible_state: FormioData | None = None,
) -> None:
    """
    Process the visibility of the components inside the configuration, by checking if
    they were hidden because of conditional logic or a hidden parent, and clearing the
    value when applicable (``clearOnHide`` is ``True``).

    Note that the data mutations are applied directly.

    :param configuration: Configuration-like: can be a Formio configuration, component,
      or column.
    :param data: Data used for processing.
    :param wrapper: Formio configuration wrapper. Required for component lookup.
    :param parent_hidden: Indicates whether the parent component was hidden. Note that
      the conditional will not be evaluated at all when this is set to ``True``.
    :param get_evaluation_data: Function used to get the evaluation data used during
      evaluation of the conditional. If not provided, ``data`` will be used instead.
    :param data_for_visible_state: The data used to restore values when flipping
      visibility states.
    """
    for component in configuration.get("components", []):
        key = component["key"]
        clear_on_hide = component.get("clearOnHide", True)

        hidden = parent_hidden or is_hidden(
            component,
            get_evaluation_data(data) if get_evaluation_data else data,
            wrapper,
        )

        # Need to check whether the component holds submission data, as we do not have
        # to clear those that don't (fieldset, content, softRequiredErrors, etc.)
        holds_submission_data = register.holds_submission_data(component)
        if hidden and clear_on_hide and holds_submission_data:
            data.pop(key, None)

        # if it's visible, check if any input data should be restored because earlier
        # logic rules may have cleared it (visible -> hidden -> visible)
        if not hidden and data_for_visible_state is not None and holds_submission_data:
            if data.get(key) != (original_value := data_for_visible_state.get(key)):
                # restore the value from the original input data - likely there was a
                # sequence in logic that lead to the data being cleared because of hidden
                # state, while a subsequent action makes the component visible again. In
                # that case, the frontend will have the component visible and data can
                # be entered, which needs to be grabbed from the initial data to avoid
                # wiping user input.
                data[key] = original_value

        # Apply the visibility to children components, if applicable
        register.apply_visibility(
            component,
            data,
            wrapper,
            parent_hidden=hidden,
            get_evaluation_data=get_evaluation_data,
            data_for_visible_state=data_for_visible_state,
        )
