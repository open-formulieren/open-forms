"""
Datastructures tailored to work with Formio-shaped form definitions.
"""

from __future__ import annotations

import copy
from collections import UserDict
from collections.abc import (
    Collection,
    Iterator,
    MutableMapping,
    MutableSequence,
    Sequence,
)
from datetime import date, datetime, time
from itertools import pairwise
from typing import assert_never

import msgspec
import structlog
from dateutil.relativedelta import relativedelta
from nutree import Node, SkipBranch, Tree

from .components import AnyComponent, Columns, EditGrid, Fieldset
from .tree import _calc_component_data_id, build_component_tree
from .typing import ComponentDict, MutableComponentValue

logger = structlog.stdlib.get_logger(__name__)


def _require_string_key(key: object) -> str:
    """
    Validate and narrow the 'key' type.
    """
    if not isinstance(key, str):
        raise TypeError("Data keys must be strings.")
    return key


def _backfill_arraylike[T](
    data_to_backfill: MutableSequence[T],
    *,
    until_index: int,
    value: T,  # value to use for backfilled elements
    # for logging - bound logging context negatively affects performance, so we defer
    # the log binding until when something actually needs to be logged
    key: str,
    segment: str | int,
) -> None:
    num_to_add = until_index + 1 - len(data_to_backfill)
    data_to_backfill.extend(copy.copy(value) for _ in range(num_to_add))
    if num_to_add > 1:
        logger.warning(
            "sparse_sequence_backfilled",
            key=key,
            segment=segment,
            extra_elements_added=num_to_add - 1,
        )


class FormioData(UserDict):
    """
    Handle formio (submission) data transparently.

    Form.io supports component keys in the format 'topLevel.nested' which get converted
    to deep-setting of object properties (using ``lodash.set`` internally). This
    datastructure mimicks that interface in Python so we can more naturally perform
    operations like:

    .. code-block:: python

        data = FormioData()
        for component in iter_components(...):
            data[component["key"]] = ...

    without having to worry about potential deep assignments or leak implementation
    details.

    .. warning::

        Internally, the data is saved in a nested dictionary structure, which means it
        is NOT useful to iterate over the values using ``FormioData.items()``. For
        nested keys ({"foo.bar": "baz"}), you will NOT get the complete key if you do
        this, but only the top-level key "foo" with value {"bar": "baz"}.

        Unfortunately, we cannot block ``.items()`` from being used completely, as
        serializers need to be able to iterate over the data.

    .. warning::

        This datastructure is used in ⚡ performance critical paths. See the github
        discussion thread (https://github.com/open-formulieren/open-forms/pull/6971#discussion_r4875068825)
        for a benchmark script to check code changes for potential performance
        regressions.

    """

    data: dict[str, MutableComponentValue]

    def __getitem__(self, key: str) -> MutableComponentValue:
        """
        Get a value from the internal data dict.

        Keys are expected to be strings and can indicate nested data, e.g.
        ``variable.key``.
        """
        key = _require_string_key(key)

        if "." not in key:
            return self.data[key]

        value = self.data
        raise_error = False
        for k in key.split("."):
            if isinstance(value, dict):
                try:
                    value = value[k]
                except KeyError:
                    raise_error = True
            elif isinstance(value, list):
                try:
                    value = value[int(k)]
                except (ValueError, IndexError):
                    raise_error = True
            else:
                raise_error = True

            if raise_error:
                raise KeyError(f"Key '{key}' is not present in the data")

        return value

    def __setitem__(self, key: str, item: MutableComponentValue):
        """
        Set a value to the internal data dict.

        Keys are expected to be strings and can indicate nested data, e.g.
        ``variable.key``.

        When processing the assignment value, we (mostly) follow Formio.js' rules, which
        are cursed at times. Exceptions are made for those situations where our own
        renderer doesn't support the use case. The relevant rules are:

        1. Value types may not change - if there's already something present, raise
           rather than doing implicit type mangling.
        2. If a segment of the key (part between periods) is numeric/integer, treat it
           as an array index if possible.

           1. If there's no data yet, create a list
           2. If there's data that is not a list, it must be a dict, in which case we
              use the segment as a string key lookup/assignment.

        3. Missing (intermediate) data is created if necessary.
        """
        key = _require_string_key(key)

        if "." not in key:
            self.data[key] = item
            return

        # process the key segment-by-segment
        segments = key.split(".")
        data: MutableComponentValue = self.data

        for segment, next_segment in pairwise(segments):
            child: MutableComponentValue
            # ⚡ if we get index access for an array that doesn't yet exist, ensure
            # we initialize a list, otherwise a dict. This default is created inline
            # only where it's needed rather than upfront for every segment - this is a
            # deliberate performance optimization, as most of the time the
            # (intermediate) containers already exist.

            match data:
                # plain dict and list checks as performance optimization - note the
                # assertion in the ``case _:`` branch for the type-checker level checks
                case dict():
                    # ⚡ written as membership test + explicit assignment instead of
                    # ``data.setdefault(...)`` for performance reasons - it avoids the
                    # double lookup and creating a throwaway default container.
                    if segment in data:
                        child = data[segment]
                    else:
                        child = data[segment] = [] if next_segment.isdigit() else {}
                case list():
                    # if we're looking at a mutable sequence (read: list) as container,
                    # then the segment *must* be numeric and support casting to int,
                    # as other kinds of index/key access on sequences don't make sense.
                    # If this cast fails, we want to see it in Sentry because it implies
                    # a real bug.
                    index = int(segment)

                    # if the index is beyond the range of the current sequence length,
                    # we should populate the element at that index rather and use that
                    # as child. However, this requires a compromise:
                    #
                    # - indices may be sparse, but python lists don't support that,
                    #   which requires us fill in the blanks for a dense list, which
                    #   is essentially "inventing" data
                    # - use dicts insteads of lists, but then the expected collection
                    #   type is a mismatch with the intention of the key/key segments
                    #
                    # We stick to a consistent type here and go with a dense list, but
                    # log a warning as this is funky behaviour that should be
                    # discouraged.
                    #
                    # ⚡ the branches below are written this way for performance
                    # reasons. The existing-index case (most common) does no extra work,
                    # and appending a single element (filling repeating groups in
                    # order) uses a plain ``append`` rather than the (much slower)
                    # generic backfill helper.
                    if index == (size := len(data)):
                        data.append([] if next_segment.isdigit() else {})
                    elif index > size:
                        _backfill_arraylike(
                            data,
                            until_index=index,
                            value=[] if next_segment.isdigit() else {},
                            key=key,
                            segment=segment,
                        )

                    # now the index is guaranteed to exist
                    child = data[index]
                case (
                    str()
                    | int()
                    | float()
                    | datetime()
                    | date()
                    | time()
                    | relativedelta()
                    | None
                ):
                    raise TypeError(f"{type(data)} does not support key/index access.")
                case _:  # pragma: no cover
                    # ⚡ - case dict() and case list() matching are use for performance,
                    # this assertion exists to catch surprises since officially we
                    # support any mutable mapping / mutable sequence
                    assert not isinstance(data, MutableMapping | MutableSequence)
                    assert_never(data)

            # recurse into the data structure and treat the child as parent now
            data = child

        # pairwise ends at the last pair, so `next_segment` is never looked up, meaning
        # we need one last lookup/assignment for the last segment
        last_segment: str | int = segments[-1]
        if last_segment.isdigit():
            # NOTE there may be an edge case where selectboxes option values are numeric
            # string option values (e.g. ``"0"``), for which assignment to this string
            # key would not be possible. For selectboxes, you must assign the object
            # value as a whole, not assign a nested key, so to the best of our
            # knowledge, this is not something that's possible in Open Forms.
            # See https://github.com/open-formulieren/open-forms/pull/6971#discussion_r4875431933
            # for the Github review discussion.
            last_segment = int(last_segment)

        # finally, assign the value
        # ⚡ plain ``list``/``dict`` instance checks are used instead of the
        # ``MutableSequence``/``MutableMapping`` ABCs for performance reasons - ABC
        # instance checks are significantly slower and this is a hot code path.
        match last_segment:
            case int() if isinstance(data, list):
                size = len(data)
                # NOTE: written with an early-return ``append`` fast path for
                # performance reasons - appending right at the end of the list is the
                # common case and doesn't need the generic backfill helper.
                if last_segment == size:
                    data.append(item)
                    return
                if last_segment > size:
                    # best-effort - guess the type from the first element or fall back
                    # to empty string. We have nothing better to guess from
                    backfill_value = data[0] if size > 0 else ""
                    _backfill_arraylike(
                        data,
                        until_index=last_segment,
                        value=backfill_value,
                        key=key,
                        segment=last_segment,
                    )
                data[last_segment] = item
            case str() if isinstance(data, dict):
                data[last_segment] = item
            # it's some kind of primitive, which does not support key/index operations
            case _:
                # ⚡ - case dict() and case list() matching are use for performance,
                # this assertion exists to catch surprises since officially we
                # support any mutable mapping / mutable sequence
                assert not isinstance(data, MutableMapping | MutableSequence)
                raise TypeError(f"{type(data)} does not support key/index access.")

    def __contains__(self, key: object) -> bool:
        """
        Check if the key is present in the data container.

        This gets called via ``formio_data.get(...)`` to check if the default needs to
        be returned or not. Keys are expected to be strings taken from ``variable.key``
        fields.
        """
        key = _require_string_key(key)

        if "." not in key:
            return key in self.data

        value = self.data
        for k in key.split("."):
            if isinstance(value, dict):
                try:
                    value = value[k]
                except KeyError:
                    return False
            elif isinstance(value, list):
                try:
                    value = value[int(k)]
                except (ValueError, IndexError):
                    return False
            else:
                return False

        return True

    def __delitem__(self, key: str) -> None:
        """
        Delete an item from the internal data dict.

        Keys are expected to be strings and can indicate nested data, e.g.
        ``variable.key``.
        """
        key = _require_string_key(key)

        if "." not in key:
            del self.data[key]
            return

        path, last = key.rsplit(".", 1)
        error = KeyError(f"Key '{key}' is not present in the data")
        try:
            container = self[path]
        except KeyError:
            raise error

        if isinstance(container, dict):
            try:
                del container[last]
            except KeyError:
                raise error
        elif isinstance(container, list):
            try:
                container.pop(int(last))
            except (ValueError, IndexError):
                raise error
        else:
            raise error


def _is_hidden(*args, **kwargs):
    raise NotImplementedError(
        "Requires the formio.visibility module to be ported, which is scheduled for"
        "a later time!"
    )


class FormioConfig:
    """
    Process formio configurations in the Python domain.

    Uses a proper tree-processing library under the hood to model the component tree
    definition, while making sure all component operations are done with/on msgspec
    structs. It's the bridge/glue between :attr:`formio.AnyComponent` and tree
    visiting/processing of a Formio configuration shape.

    Tree building validates component key uniqueness and uses namespaced addressing
    for editgrid component children.
    """

    _tree: Tree | None = None
    _converted_components: MutableSequence[AnyComponent] | None = None

    def __init__(
        self,
        name: str,
        components: Sequence[ComponentDict],
    ):
        self.name = name
        self._components = components

    @property
    def components(self) -> Sequence[AnyComponent]:
        if self._converted_components is None:
            self._converted_components = msgspec.convert(
                self._components,
                type=MutableSequence[AnyComponent],
            )
        return self._converted_components

    @property
    def tree(self) -> Tree[AnyComponent]:
        """
        Parse the formio form definition to msgspec structs and return the tree.

        We grab the raw component definition dicts and parse this as Formio definition
        with msgspec, to convert it all into proper Python datatypes. Then we process
        the result into a proper tree structure using the ``nutree`` package for easier
        handling later on (such as lookups, filtering. depth derivation...).

        :raises: :class:`nutree.common.UniqueConstraintError` if non-unique component
          keys are used.

        .. todo:: Wrap errors in DuplicateKeyError
        """
        if self._tree is None:
            self._tree = build_component_tree(self.name, self.components)
        return self._tree

    def __iter__(self) -> Iterator[AnyComponent]:
        """
        Yield the components present in the configuration.

        Each (unique) component is guaranteed to be yielded only once.

        Components inside edit grids are *NOT* included/yielded - if those need to
        be processed separately, you can probably create a nested :class:`FormioConfig`
        from them and perform your processing in a recursive way.
        """
        for node in self.tree:
            yield node.data

    def __contains__(self, key: str) -> bool:
        """
        Test whether a component with ``key`` exists in the formio definition.
        """
        node = self.tree.find_first(data_id=key)
        return node is not None

    def __getitem__(self, key: str) -> AnyComponent:
        """
        Look up the component in the formio definition by its ``key``.
        """
        node = self.tree.find_first(data_id=key)
        if node is None:
            raise KeyError(f"Component with key '{key}' not found.")
        return node.data

    def get_parents(
        self, key: str, *, ignore_editgrid_prefix: bool = False, add_self: bool = False
    ) -> Sequence[AnyComponent]:
        """
        Given a component key, return its parent components.

        Parents are ordered from root to leaf, excluding the component for which the
        parents are requested itself.

        Only *components* are returned as parents, e.g. a column in the columns
        component type is not considered a parent.

        :param key: The ``key`` that identifies the component for which the parents are
          being looked up.
        :param ignore_editgrid_prefix: editgrid component children are not resolved by
          their component key by default, and instead require the editgrid component key
          to be included as part of the namespaced lookup. Ignoring the editgrid prefix
          *does* allow direct resolution under the assumption that the child keys are
          unique in the whole tree. This is a legacy escape hatch and should be avoided.
        :param add_self: Whether to include the component for which the parents being
          looked up to the result or not.
        """
        node = self.tree.find_first(data_id=key)

        if node is None and ignore_editgrid_prefix:
            # provide a match function that compares directly against each component key,
            # rather than looking up by data_id
            node = self.tree.find_first(match=lambda node: node.data.key == key)

        if node is None:
            raise ValueError(
                f"Invalid component key '{key}' specified - it does not exist."
            )
        parent_nodes = node.get_parent_list(add_self=add_self, bottom_up=False)
        return [parent.data for parent in parent_nodes]

    def get_children(self, key: str) -> Collection[AnyComponent]:
        """
        Get all 'real' child components of the component with the provided key.

        Note that editgrid components are considered leaf nodes - its children (which
        act as a blueprint) are not returned.
        """
        node = self.tree.find_first(data_id=key)
        if node is None:
            raise ValueError(
                f"Invalid component key '{key}' specified - it does not exist."
            )

        children: list[AnyComponent] = []

        def on_visit(_node: Node[AnyComponent], memo: object) -> None:
            component = _node.data
            children.append(component)
            if isinstance(component, EditGrid):
                raise SkipBranch

        node.visit(callback=on_visit, add_self=False)

        return children

    def is_hidden(self, key: str, values: FormioData) -> bool:
        """
        Determine whether the component with key ``key`` is hidden.

        The component is hidden if its own visibility state is hidden, or if any of
        it's parents/ancestors are hidden.

        .. todo: Complete the _is_hidden helper before taking this into production :)
        """
        nodes = [*self.get_parents(key), self[key]]
        return any(_is_hidden(node, values, self) for node in nodes)

    def replace_component_with(
        self, *, original: AnyComponent, replacement: AnyComponent
    ) -> None:
        """
        Replace the original component with the provided replacement component.

        This updates the parent datastructure as well as the internal tree structure,
        making it seem as if the original component never existed. Components do not
        have to be the same component type. Usually you'll want to make them have the
        same ``key`` though.

        This does *not* support replacing components that are ``editgrid`` children,
        or components that aren't leaf nodes.

        :raises KeyError: if the original component was not found in the tree.
        """
        # find the node in the tree to be able to figure out the parent to update
        node = self.tree.find_first(data=original)
        # The component may not belong to the tree at all, or it's an editgrid child and
        # not found because it's stored under a different data ID than what's calculated
        # by the tree. That's okay, since we don't allow editgrids anyway - there's no
        # real use case since only `npFamilyMembers` (deprecated!) does this replacement
        # trick.
        if node is None:
            raise KeyError(
                f"Component with key '{original.key}' not found. If it's a child of an "
                "editgrid component: editgrids are not supported."
            )

        # a fieldset or columns without children is considered a leaf node in the tree (!)
        original_is_leaf = node.is_leaf() and not isinstance(
            original, Fieldset | Columns
        )
        if not original_is_leaf or isinstance(replacement, Fieldset | Columns):
            raise TypeError("Only leaf nodes are supported.")

        # find the component in its parent data structure and do the replacement there,
        # or update the top-level configuration store
        match parent := node.parent:
            case Node(data=Fieldset() as fieldset):
                index = fieldset.components.index(original)
                fieldset.components[index] = replacement
            case Node(data=Columns() as columns):
                for column in columns.columns:
                    if original not in column.components:
                        continue
                    index = column.components.index(original)
                    column.components[index] = replacement
                    break
            case None:
                assert self._converted_components is not None
                index = self._converted_components.index(original)
                self._converted_components[index] = replacement
            case _:  # pragma: no cover
                raise RuntimeError(f"Unsupported parent type {type(parent.data)!r}")

        # update the tree structure as well, replacing the data and data ID of the node
        node.set_data(
            data=replacement,
            data_id=_calc_component_data_id(tree=self.tree, data=replacement),
        )
