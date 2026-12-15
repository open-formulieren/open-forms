from __future__ import annotations

from collections.abc import Iterator, Sequence

from formio.datastructures import FormioData

from .typing import Component, EditGridComponent, FormioConfiguration
from .utils import iter_components
from .visibility import is_hidden

# TODO: mechanism to wrap/mark root components?


class DuplicateKeyError(Exception):
    """
    Error raised for unique component key violations.
    """

    def __init__(self, key: str, *args):
        super().__init__(*args)
        self.key = key


def _get_editgrid_component_map(component: EditGridComponent) -> dict[str, Component]:
    """
    Given an edit grid component, return a component map with namespaced keys.
    """
    component_map: dict[str, Component] = {}
    for nested in iter_components(component, recursive=True):
        component_map[f"{component['key']}.{nested['key']}"] = nested

        # and this needs to recurse, of course...
        if nested["type"] == "editgrid":
            component_map.update(
                {
                    f"{component['key']}.{key}": value
                    for key, value in _get_editgrid_component_map(nested).items()
                }
            )

    return component_map


type ParentKey = str
type ChildKey = str

type Branch = Sequence[Component]  # component tree branch, from root to (leaf) node


class FormioConfigurationWrapper:
    """
    Wrap around the Formio configuration dictionary for further processing.

    This datastructure caches the internal datastructure to optimize mutations of the
    formio configuration.
    """

    _configuration: FormioConfiguration
    # depth-first ordered of all components in the formio configuration tree
    _cached_component_map: dict[str, Component] | None = None

    _parent_refs: dict[ChildKey, ParentKey]
    """
    Mapping of child component key to its parent component key.

    If a component has no parents, the key is not present at all.
    """

    def __init__(
        self, configuration: FormioConfiguration, *, validate_unique_keys: bool = False
    ):
        self._configuration = configuration
        # this flag should not be necessary, but we likely need to address #2713 first
        self.validate_unique_keys = validate_unique_keys
        self._parent_refs = {}

    @property
    def component_map(self) -> dict[str, Component]:
        if self._cached_component_map is None:
            self._cached_component_map = {}

            for component in iter_components(
                self.configuration,
                recursive=True,
                parent_map=self._parent_refs,
            ):
                # Keys are supposed to be unique for the entire form, and the frontend
                # validates this. However, frontend validation can be bypassed so we
                # perform an additional check that can be used by backend validation.
                if (
                    key := component["key"]
                ) in self._cached_component_map and self.validate_unique_keys:
                    raise DuplicateKeyError(key)

                # first, ensure we add every component by its own key so that we can
                # look it up. This is okay because we just validated its uniqueness.
                # Even if the key is present in an edit grid (repeating group), we lean
                # on this uniqueness guarantee. Note that formio is perfectly fine with
                # a root 'foo' key and 'foo' key inside an editgrid. Our behaviour is
                # different from that because of historical reasons...
                self._cached_component_map[key] = component

                # now, formio itself addresses components inside an edit grid with the
                # pattern ``<editGridKey>.<componentKey>`` (e.g. in simple conditionals),
                # which means that we also need to add the editgrid components to our
                # 'registry' for easy lookups. See GH issue #4247 for one possible way
                # this can cause crashes. So, we add the nested components with a
                # namespaced key too.
                #
                # NOTE - this could conflict with a component outside the editgrid with
                # this specific, explicit key. At the time of writing, this crashes on
                # Formio's own demo site because it can't properly resolve the component,
                # so we do not need to consider this case (it's broken anyway).
                if component["type"] == "editgrid":
                    editgrid_components = _get_editgrid_component_map(component)  # type: ignore
                    self._cached_component_map.update(editgrid_components)

        return self._cached_component_map

    def __iter__(self) -> Iterator[Component]:
        """
        Yield the components in the configuration by looping over this object.

        Each (unique) component is guaranteed to be yielded only once, even though
        it may be present multiple times in the internal datastructures.
        """
        seen = set()
        for component in self.component_map.values():
            # dicts are not hashable, the memory address is a stable reference
            component_id = id(component)
            if component_id in seen:
                continue
            yield component
            seen.add(component_id)

    def __contains__(self, key: str) -> bool:
        return key in self.component_map

    def __getitem__(self, key: str) -> Component:
        return self.component_map[key]

    def __add__(
        self, other_wrapper: FormioConfigurationWrapper
    ) -> FormioConfigurationWrapper:
        self._configuration["components"] += other_wrapper._configuration["components"]
        self.component_map.update(other_wrapper.component_map)
        self._parent_refs.update(other_wrapper._parent_refs)
        return self

    @property
    def configuration(self) -> FormioConfiguration:
        return self._configuration

    def get_parent(self, key: str) -> Component | None:
        """
        Given a component key, return its parent component if there is a parent.

        Only *components* are returned as parents, e.g. a column in the columns
        component type is not considered a parent.
        """
        # this lookup forces evaluation of the component map which populates the
        # parent refs map
        if key not in self.component_map:
            raise ValueError(
                f"Invalid component key '{key}' specified - it does not exist."
            )
        if (parent_key := self._parent_refs.get(key)) is None:
            return None
        return self.component_map[parent_key]

    def get_branch(self, key: str) -> Branch:
        # walk up the tree and collect parent nodes until we arrive at the root
        branch: list[Component] = [self[key]]
        node_key = key
        while parent := self.get_parent(node_key):
            branch.insert(0, parent)
            node_key = parent["key"]
        return branch

    def is_hidden(self, key: str, values: FormioData) -> bool:
        nodes = self.get_branch(key)
        return any(is_hidden(node, values, self) for node in nodes)

    def get_child_component_keys(self, key: str) -> set[str]:
        """
        Get all child component keys for an arbitrary component key.

        :param key: The component key.
        :returns: A set of children component keys. Will be an empty set if the
          component does not contain any children.
        """
        return {
            child["key"]
            for child in iter_components(
                self.component_map[key], recursive=True, recurse_into_editgrid=False
            )
        }
