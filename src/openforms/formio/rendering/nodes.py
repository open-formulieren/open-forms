from __future__ import annotations

import copy
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from django.conf import settings

from openforms.submissions.models import SubmissionStep
from openforms.submissions.rendering.base import Node
from openforms.submissions.rendering.constants import RenderModes

from ..service import (
    FormioConfigurationWrapper,
    FormioData,
    format_value,
    get_component_empty_value,
    holds_submission_data,
)
from ..typing import Component
from ..utils import iter_components
from ..visibility import is_hidden

if TYPE_CHECKING:
    from openforms.submissions.rendering import Renderer

    from .default import EditGridGroupNode


@dataclass
class RenderConfiguration:
    """
    Component-level property configuration to control output.

    Whether a component should be emitted or not is/can be configured on the component
    in the form designer. In the event that this key is missing from the component (
    because it is not supported or is a form definition from before this feature
    landed), then fall back using the ``default``.
    """

    key: str | None
    default: bool


@dataclass
class ComponentNode(Node):
    component: Component
    step_data: FormioData
    depth: int = 0
    is_layout = False
    path: str = ""  # Path in the data (#TODO rename to data_path?)
    json_renderer_path: str = ""  # Special data path used by the JSON rendering in openforms/formio/rendering/nodes.py #TODO Refactor?
    parent_node: Node | None = None

    @staticmethod
    def build_node(
        step_data: FormioData,
        component: Component,
        renderer: Renderer,
        path: str = "",  # Path in the data
        json_renderer_path: str = "",
        depth: int = 0,
        parent_node: Node | None = None,
    ) -> ComponentNode:
        """
        Instantiate the most specific node type for a given component type.
        """
        from .registry import register

        assert "type" in component
        node_cls = register[component["type"]]
        nested_node = node_cls(
            step_data=step_data,
            component=component,
            renderer=renderer,
            depth=depth,
            path=path,
            json_renderer_path=json_renderer_path,
            parent_node=parent_node,
        )
        return nested_node

    @property
    def is_visible(self) -> bool:
        """
        Implement the logic to determine if a component is visible.

        See https://github.com/open-formulieren/open-forms/issues/1451#issuecomment-1077506877
        for a diagram of the logic powering this.

        Summarized, a component is visible for a given render mode if the component-level
        configuration says so (while falling back to some defaults for older configurations).

        The exceptions to this are:

        - fieldsets are visible if:

          - any of the children is visible (no render_mode dependency)
          - not `hidden` (no render_mode dependency)
          - (not `hideHeader`) -> render children, but not the label

        - fieldsets:

          - never render the label

        - wysiwyg:

          - in PDF and summary if visible

        These exceptions are handled in more specific subclasses to avoid massive if-else
        branches again, see :mod:`openforms.formio.rendering.default`.
        """
        from .conf import RENDER_CONFIGURATION  # circular import
        from .default import EditGridGroupNode

        # everything is emitted in export mode to get consistent columns
        # the same happens with the registration in order to include hidden fields as
        # well
        visible_modes = {RenderModes.export, RenderModes.registration}
        if settings.DISABLE_SENDING_HIDDEN_FIELDS:
            visible_modes.remove(RenderModes.registration)
        if self.mode in visible_modes:
            return True

        formio_config_wrapper = self.renderer.submission.total_configuration_wrapper

        # explicitly hidden components never show up. Note that this property can be set
        # by logic rules or by frontend logic!
        # We only pass the step data, since frontend logic only has access to the
        # current step data.
        parent_editgrid_group_node = self._get_parent_editgrid_group_node()
        if isinstance(parent_editgrid_group_node, EditGridGroupNode):
            if not self._is_visible_in_editgrid_item(
                formio_config_wrapper, parent_editgrid_group_node
            ):
                return False
        elif is_hidden(
            self.component,
            self.step_data,
            configuration=formio_config_wrapper,
        ):
            return False

        render_configuration = RENDER_CONFIGURATION[self.mode]
        # it's possible the end-user cannot explicitly configure the visibility, in
        # which case the system default is used.
        if render_configuration.key is None:
            return render_configuration.default

        # if there is a property key, try to read it but fall back to the system default
        # if it's absent.
        should_render = self.component.get(
            render_configuration.key, render_configuration.default
        )
        return should_render

    def _get_parent_editgrid_group_node(self) -> EditGridGroupNode | None:
        """
        Fetch the closest parent node of the type `EditGridGroupNode`.
        """
        from .default import EditGridGroupNode

        parent = self.parent_node
        while True:
            if isinstance(parent, EditGridGroupNode):
                return parent
            elif isinstance(parent, ComponentNode) and (
                grandparent := parent.parent_node
            ):
                parent = grandparent
            else:
                return None

    def _is_visible_in_editgrid_item(
        self,
        formio_config_wrapper: FormioConfigurationWrapper,
        editgrid_group_node: EditGridGroupNode,
    ) -> bool:
        # Frontend logic for repeating group does not specify the index of the
        # iteration. So we need to look at the data for a specific iteration to
        # figure out if a field within the iteration is visible
        artificial_repeating_group_data = copy.deepcopy(self.step_data)
        current_iteration_data = self.step_data.get(self.path, None)
        artificial_repeating_group_data[editgrid_group_node.path] = (
            current_iteration_data
        )
        return not is_hidden(
            self.component,
            artificial_repeating_group_data,
            # we can pass the root config wrapper because all editgrid item component
            # keys are already exposed in the config wrapper with their prefixed paths
            configuration=formio_config_wrapper,
        )

    @property
    def key(self):
        assert "key" in self.component
        return self.component["key"]

    @property
    def label(self) -> str:
        """
        Obtain the (human-readable) label for the Formio component.
        """
        assert "key" in self.component
        if self.mode == RenderModes.export:
            return self.component["key"]
        return self.component.get("label") or self.component["key"]

    @property
    def value(self) -> Any:
        """
        Obtain the value from the submission for this component.

        Note that this returns a native Python object for the relevant Formio
        components (date/time/datetime).
        """
        path = f"{self.path}.{self.key}" if self.path else self.key

        empty_value = (
            get_component_empty_value(self.component)
            if self.renderer.mode == RenderModes.registration
            else None
        )

        value = self.step_data.get(path, empty_value)
        return value

    def get_children(self) -> Iterator[ComponentNode]:
        """
        Yield the child components if this component is a container type.
        """
        for component in iter_components(configuration=self.component, recursive=False):
            yield ComponentNode.build_node(
                step_data=self.step_data,
                component=component,
                renderer=self.renderer,
                depth=self.depth + 1,
                path=self.path,
                json_renderer_path=(
                    f"{self.json_renderer_path}.{self.key}"
                    if self.json_renderer_path
                    else self.key
                ),
                parent_node=self,
            )

    def __iter__(self) -> Iterator[ComponentNode]:
        """
        Yield depth-first children, including itself.
        """
        if not self.is_visible:
            return

        # in export mode, only emit if the component holds submission data
        if self.mode != RenderModes.export or holds_submission_data(self.component):
            yield self

        for child in self.get_children():
            if not child.is_visible:
                continue
            yield from child

    @property
    def html_id(self) -> str:
        """
        Calculate the unique HTML ID for this node/component.

        Typically used in the submission PDF to set up accessibility links between
        sections and titles/labels.
        """
        return f"{self.path}.{self.key}" if self.path else self.key

    @property
    def spans_full_width(self) -> bool:
        """
        Whether the display value spans the full width rather than 2 columns.
        """
        return False

    @property
    def layout_modifier(self) -> str:
        """
        For HTML based rendering, potentially emit a layout modifier.
        """
        return "root" if self.component.get("_is_root", False) else ""

    def apply_to_labels(self, f: Callable[[str], str]) -> None:
        """
        Apply a function f to all labels.
        """
        if "label" in self.component:
            self.component["label"] = f(self.component["label"])

    @property
    def display_value(self) -> str | Any:
        """
        Format the value according to the render mode and/or output content type.

        This applies the registry of Formio formatters to the value based on the
        component type, using :func:`openforms.formio.service.format_value`.
        """
        # in export mode, expose the raw datatype
        if self.mode == RenderModes.export:
            return self.value
        return format_value(self.component, self.value, as_html=self.renderer.as_html)

    @property
    def indent(self) -> str:
        return "    " * self.depth if not self.as_html else ""

    def render(self) -> str:
        """
        Output a simple key-value pair of label and value.
        """
        return f"{self.indent}{self.label}: {self.display_value}"


@dataclass
class FormioNode(Node):
    step: SubmissionStep

    def render(self) -> Literal[""]:
        return ""

    def get_children(self) -> Iterator[ComponentNode]:
        assert self.step.form_step  # nosec: intended use of B101
        configuration = self.step.form_step.form_definition.configuration

        state = self.step.submission.variables_state
        data = state.get_data(include_unsaved=False, submission_step=self.step)
        for component in iter_components(configuration, recursive=False):
            child_node = ComponentNode.build_node(
                step_data=data,
                component=component,
                renderer=self.renderer,
            )
            yield from child_node
