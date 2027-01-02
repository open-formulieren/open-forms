from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from formio import (
    AnyComponent,
    FormioConfig,
    FormioData,
)
from formio.visibility import is_hidden

from .registry import register


class GetEvaluationData(Protocol):
    def __call__(self, data: FormioData) -> FormioData:
        """Get evaluation data context."""
        ...


def process_visibility(
    components: Sequence[AnyComponent],
    data: FormioData,
    config: FormioConfig,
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

    :param components: Components to process.
    :param config: Wrapped formio configuration, ready for processing and component
      lookups by key. Used for the root component nodes to start conditional evaluation
      and as component key lookup store for keys referenced in conditional expressions.
    :param data: Data used for processing.
    :param parent_hidden: Indicates whether the parent component was hidden. Note that
      the conditional will not be evaluated at all when this is set to ``True``.
    :param get_evaluation_data: Function used to get the evaluation data used during
      evaluation of the conditional. If not provided, ``data`` will be used instead.
    :param data_for_visible_state: The data used to restore values when flipping
      visibility states.
    """
    for component in components:
        key = component.key
        # FIXME: only consider components that define clear_on_hide (e.g. exclude content)
        clear_on_hide = getattr(component, "clear_on_hide", True)

        hidden = parent_hidden or is_hidden(
            component,
            get_evaluation_data(data) if get_evaluation_data else data,
            config,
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
            config,
            parent_hidden=hidden,
            get_evaluation_data=get_evaluation_data,
            data_for_visible_state=data_for_visible_state,
        )
