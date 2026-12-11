from collections.abc import MutableSet, Sequence
from itertools import pairwise
from string import ascii_letters, digits
from typing import get_args, get_type_hints

from hypothesis import strategies as st

from ..components import (
    AnyComponent,
    Column,
    Columns,
    EditGrid,
    Email,
    Fieldset,
    TextField,
)


def formio_key():
    """
    A search strategy that produces valid Formio.js key values.

    Formio.js keys must start and end with an alphanumeric character. Dashes and dots
    as separators are allowed. A value like ``foo..bar`` is valid, in the resulting
    data structure empty strings are used as keys:
    ``{"foo": {"": {"bar": $value}}}``

    See :func:`openforms.formio.validators.variable_key_validator` for the
    validator implementation.

    This strategy differs slightly from the validator - it will generate keys with a
    maximum length of 100 chars.
    """
    alphabet = ".-" + ascii_letters + digits
    return st.from_regex(r"\A(\w|\w[\w.\-]{0,98}\w)\Z", alphabet=alphabet)


def _text() -> st.SearchStrategy[str]:
    # No null bytes - these values end up in JSONB columns in Postgres.
    return st.text(
        alphabet=st.characters(codec="utf-8", exclude_characters="\x00"),
        max_size=50,
    )


@st.composite
def _multiple_and_default_value(
    draw: st.DrawFn,
    value_strategy: st.SearchStrategy[str],
) -> tuple[bool, str | Sequence[str]]:
    """
    Draw a ``multiple`` flag and a ``default_value`` that is consistent with it.

    Components that support ``multiple`` validate in ``__post_init__`` that the
    default value is a list when ``multiple=True`` and a scalar otherwise.
    """
    multiple = draw(st.booleans())
    default_value = (
        draw(st.lists(value_strategy, max_size=3)) if multiple else draw(value_strategy)
    )
    return multiple, default_value


@st.composite
def unique_formio_key(draw: st.DrawFn, used_keys: MutableSet[str]) -> str:
    """
    Draw a valid Formio.js key that is not yet in ``used_keys``, and record it.

    Share a single ``used_keys`` set between all the components of a tree to
    guarantee that keys are unique within that tree.
    """
    key = draw(formio_key().filter(lambda k: k not in used_keys))
    used_keys.add(key)
    return key


@st.composite
def textfield_component(
    draw: st.DrawFn, key: st.SearchStrategy[str] | None = None
) -> TextField:
    multiple, default_value = draw(_multiple_and_default_value(_text()))
    return TextField(
        key=draw(formio_key() if key is None else key),
        label=draw(_text()),
        multiple=multiple,
        default_value=default_value,
        description=draw(_text()),
        tooltip=draw(_text()),
        placeholder=draw(_text()),
        hidden=draw(st.booleans()),
        clear_on_hide=draw(st.booleans()),
        is_sensitive_data=draw(st.booleans()),
    )


@st.composite
def email_component(
    draw: st.DrawFn, key: st.SearchStrategy[str] | None = None
) -> Email:
    multiple, default_value = draw(
        _multiple_and_default_value(st.just("") | st.emails())
    )
    return Email(
        key=draw(formio_key() if key is None else key),
        label=draw(_text()),
        multiple=multiple,
        default_value=default_value,
        description=draw(_text()),
        tooltip=draw(_text()),
        hidden=draw(st.booleans()),
        clear_on_hide=draw(st.booleans()),
        is_sensitive_data=draw(st.booleans()),
        confirmation_recipient=draw(st.booleans()),
    )


def _leaf_component(key: st.SearchStrategy[str]) -> st.SearchStrategy[AnyComponent]:
    """
    Components without children. Extend as more component strategies are added.
    """
    return st.one_of(textfield_component(key=key), email_component(key=key))


@st.composite
def _fieldset_component(
    draw: st.DrawFn,
    key: st.SearchStrategy[str],
    children: st.SearchStrategy[list[AnyComponent]],
) -> Fieldset:
    return Fieldset(
        key=draw(key),
        label=draw(_text()),
        components=draw(children),
        tooltip=draw(_text()),
        hidden=draw(st.booleans()),
        hide_header=draw(st.booleans()),
        clear_on_hide=draw(st.booleans()),
    )


_column_hints = get_type_hints(Column)
# The allowed Literal values, typed as such for the struct constructor.
_COLUMN_SIZES = get_args(_column_hints["size"])
assert list(_COLUMN_SIZES) == list(range(1, 13))
_COLUMN_SIZES_MOBILE = get_args(_column_hints["size_mobile"])


@st.composite
def _column_sizes(draw: st.DrawFn, max_columns: int = 4) -> list[int]:
    """
    Draw column sizes that add up to the full grid width of 12.

    Cut points are drawn on the 12-wide grid, the sizes are the distance between
    consecutive cut points. No cut points means a single, full-width column, which
    is also what Hypothesis shrinks towards.
    """
    cuts = draw(
        st.sets(st.integers(min_value=1, max_value=11), max_size=max_columns - 1)
    )
    bounds = [0, *sorted(cuts), 12]
    return [end - start for start, end in pairwise(bounds)]


@st.composite
def _column(
    draw: st.DrawFn, size: int, children: st.SearchStrategy[list[AnyComponent]]
) -> Column:
    return Column(
        size=_COLUMN_SIZES[size - 1],
        size_mobile=draw(st.sampled_from(_COLUMN_SIZES_MOBILE)),
        components=draw(children),
    )


@st.composite
def _columns_component(
    draw: st.DrawFn,
    key: st.SearchStrategy[str],
    children: st.SearchStrategy[list[AnyComponent]],
) -> Columns:
    sizes = draw(_column_sizes())
    return Columns(
        key=draw(key),
        columns=[draw(_column(size, children)) for size in sizes],
        hidden=draw(st.booleans()),
        clear_on_hide=draw(st.booleans()),
    )


@st.composite
def _editgrid_component(
    draw: st.DrawFn,
    key: st.SearchStrategy[str],
    children: st.SearchStrategy[list[AnyComponent]],
) -> EditGrid:
    return EditGrid(
        key=draw(key),
        label=draw(_text()),
        group_label=draw(_text()),
        components=draw(children),
        description=draw(_text()),
        tooltip=draw(_text()),
        hidden=draw(st.booleans()),
        hide_label=draw(st.booleans()),
        clear_on_hide=draw(st.booleans()),
        is_sensitive_data=draw(st.booleans()),
        disable_adding_removing_rows=draw(st.booleans()),
    )


def _component(
    key: st.SearchStrategy[str], max_depth: int
) -> st.SearchStrategy[AnyComponent]:
    leaf = _leaf_component(key)
    if max_depth <= 0:
        return leaf
    children = st.lists(_component(key, max_depth - 1), max_size=3)
    return st.one_of(
        leaf,
        _fieldset_component(key=key, children=children),
        _columns_component(key=key, children=children),
        _editgrid_component(key=key, children=children),
    )


@st.composite
def fieldset_component(draw: st.DrawFn, *, max_depth: int = 2) -> Fieldset:
    """
    A search strategy that produces a fieldset with (nested) child components.

    Keys are unique across the fieldset and all of its descendants.

    :param max_depth: Maximum nesting depth of container components inside this
      fieldset.
    """
    key = unique_formio_key(used_keys=set())
    children = st.lists(_component(key, max_depth), max_size=3)
    return draw(_fieldset_component(key=key, children=children))


@st.composite
def columns_component(draw: st.DrawFn, *, max_depth: int = 2) -> Columns:
    """
    A search strategy that produces a columns component with (nested) children.

    Keys are unique across the columns component and all of its descendants.

    :param max_depth: Maximum nesting depth of container components inside the
      columns.
    """
    key = unique_formio_key(used_keys=set())
    children = st.lists(_component(key, max_depth), max_size=3)
    return draw(_columns_component(key=key, children=children))


@st.composite
def editgrid_component(draw: st.DrawFn, *, max_depth: int = 2) -> EditGrid:
    """
    A search strategy that produces an editgrid with (nested) child components.

    Keys are unique across the editgrid and all of its descendants - even though
    editgrid children are namespaced, the duplicate key checks currently still treat
    them as part of the global key space.

    :param max_depth: Maximum nesting depth of container components inside this
      editgrid.
    """
    key = unique_formio_key(used_keys=set())
    children = st.lists(_component(key, max_depth), max_size=3)
    return draw(_editgrid_component(key=key, children=children))


@st.composite
def any_component(draw: st.DrawFn, *, max_depth: int = 2) -> AnyComponent:
    """
    A search strategy that produces any of the supported component types.

    If a component with children is produced, keys are unique across the subtree.

    :param max_depth: Maximum nesting depth of container components.
    """
    key = unique_formio_key(used_keys=set())
    return draw(_component(key, max_depth))


@st.composite
def component_lists(
    draw: st.DrawFn,
    *,
    min_size: int = 1,
    max_size: int | None = 10,
    max_depth: int = 2,
) -> list[AnyComponent]:
    """
    A search strategy that produces a form-like list of (nested) components.

    Keys are unique across the entire component tree, including the children of
    container components like fieldsets, columns and editgrids.

    :param max_depth: Maximum nesting depth of container components.
    """
    key = unique_formio_key(used_keys=set())
    return draw(
        st.lists(_component(key, max_depth), min_size=min_size, max_size=max_size)
    )
