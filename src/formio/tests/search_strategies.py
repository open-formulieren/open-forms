from collections.abc import Iterable, Iterator, Mapping, MutableSet, Sequence
from itertools import pairwise
from string import ascii_letters, digits
from typing import assert_never, get_args, get_type_hints

import msgspec
from hypothesis import reject, strategies as st
from typing_extensions import TypeForm

from ..base_component import (
    FAQItem,
    FAQItemExtensions,
    FAQItemTranslatableProperties,
    FAQItemTranslations,
    SupportedLanguage,
)
from ..components import (
    AnyComponent,
    Column,
    Columns,
    EditGrid,
    Email,
    Fieldset,
    Number,
    TextField,
)
from ..datastructures import FormioData
from ..typing import MutableComponentValue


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


def _text(min_size: int = 0) -> st.SearchStrategy[str]:
    # No null bytes - these values end up in JSONB columns in Postgres.
    return st.text(
        alphabet=st.characters(codec="utf-8", exclude_characters="\x00"),
        min_size=min_size,
        max_size=50,
    )


def language_code_like():
    return st.text(
        alphabet=st.characters(codec="utf-8", exclude_characters="\x00"),
        min_size=2,
        max_size=2,
    )


@st.composite
def translations[T](
    draw: st.DrawFn,
    properties: TypeForm[T],
) -> Mapping[SupportedLanguage, Mapping[T, str]]:
    """
    A search strategy that produces translation configuration for a component.
    """
    language_codes: list[SupportedLanguage] = draw(
        st.lists(
            st.from_type(SupportedLanguage),  # pyright: ignore[reportArgumentType]
            min_size=1,
            unique=True,
        ),
    )
    translations: dict[SupportedLanguage, Mapping[T, str]] = {}
    for language_code in language_codes:
        translated_properties: list[T] = draw(
            st.lists(
                st.from_type(properties),  # pyright: ignore[reportArgumentType]
                min_size=1,
                unique=True,
            ),
        )
        translations[language_code] = {
            property: draw(_text(min_size=1)) for property in translated_properties
        }
    return translations


@st.composite
def faq_item(
    draw: st.DrawFn,
    with_translations: bool | None = None,
) -> FAQItem:
    _translations: FAQItemTranslations | msgspec.UnsetType = msgspec.UNSET
    has_translations: bool
    match with_translations:
        case True:
            has_translations = True
        case False:
            has_translations = False
        case None:
            has_translations = draw(st.booleans())
        case _:  # pragma: no cover
            assert_never(has_translations)

    if has_translations:
        _translations = draw(translations(FAQItemTranslatableProperties))

    include_extensions = has_translations or draw(st.booleans())
    extensions = (
        FAQItemExtensions(translations=_translations)
        if include_extensions
        else msgspec.UNSET
    )
    return FAQItem(
        # XXX: this currently does not generate unique values
        id=draw(_text(min_size=1)),
        label=draw(_text(min_size=1)),
        content=draw(_text(min_size=1)),
        open_forms=extensions,
    )


st.register_type_strategy(FAQItem, faq_item())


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


def _number_value(
    *, allow_negative: bool, decimal_limit: int | msgspec.UnsetType
) -> st.SearchStrategy[float]:
    """
    Draw a (non-empty) number value that respects the number component configuration.
    """
    values = st.floats(
        min_value=None if allow_negative else 0.0,
        allow_nan=False,
        allow_infinity=False,
    )
    if decimal_limit is not msgspec.UNSET:
        values = values.map(lambda value: round(value, decimal_limit))
    return values


@st.composite
def number_component(
    draw: st.DrawFn, key: st.SearchStrategy[str] | None = None
) -> Number:
    allow_negative = draw(st.booleans())
    decimal_limit = draw(
        st.just(msgspec.UNSET) | st.integers(min_value=0, max_value=10)
    )
    number_value = _number_value(
        allow_negative=allow_negative, decimal_limit=decimal_limit
    )
    return Number(
        key=draw(formio_key() if key is None else key),
        label=draw(_text()),
        allow_negative=allow_negative,
        decimal_limit=decimal_limit,
        default_value=draw(st.none() | number_value),
        description=draw(_text()),
        tooltip=draw(_text()),
        hidden=draw(st.booleans()),
        clear_on_hide=draw(st.booleans()),
        is_sensitive_data=draw(st.booleans()),
    )


def _leaf_component(key: st.SearchStrategy[str]) -> st.SearchStrategy[AnyComponent]:
    """
    Components without children. Extend as more component strategies are added.
    """
    return st.one_of(
        textfield_component(key=key),
        email_component(key=key),
        number_component(key=key),
    )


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


def _iter_value_components(
    components: Iterable[AnyComponent],
) -> Iterator[AnyComponent]:
    """
    Yield the components that hold their own value.

    Layout components are transparent - their (nested) children are yielded instead.
    Editgrids are yielded as-is, since their value includes that of their children.
    """
    for component in components:
        match component:
            case Fieldset() | Columns():
                yield from _iter_value_components(
                    child for child, _ in component.iter_children()
                )
            case _:
                yield component


@st.composite
def _formio_data(draw: st.DrawFn, components: Iterable[AnyComponent]) -> FormioData:
    """
    A search strategy that produces the data for all components holding a value.

    Nested components inside layout/editgrid components get a value too.
    """
    data = FormioData()
    for component in _iter_value_components(components):
        value = draw(component_value(component))
        assert value is not msgspec.UNSET
        try:
            data[component.key] = value
        except TypeError:
            # Conflicting nested keys, like ``foo`` and ``foo.bar`` - the data
            # structure can't hold both.
            reject()
    return data


def component_value(
    component: AnyComponent,
) -> st.SearchStrategy[MutableComponentValue | msgspec.UnsetType]:
    """
    A search strategy that produces a valid value for the given component.

    Layout components (fieldset, columns) don't have a value of their own, for those
    ``msgspec.UNSET`` is produced.

    Extend as more component strategies are added.
    """
    strategy = st.SearchStrategy[MutableComponentValue | msgspec.UnsetType]
    match component:
        case TextField(multiple=multiple):
            strategy = st.lists(_text(), max_size=3) if multiple else _text()
        case Email(multiple=multiple):
            email = st.just("") | st.emails()
            strategy = st.lists(email, max_size=3) if multiple else email
        case Number(allow_negative=allow_negative, decimal_limit=decimal_limit):
            strategy = st.none() | _number_value(
                allow_negative=allow_negative, decimal_limit=decimal_limit
            )
        case EditGrid():
            item = _formio_data(component.components).map(lambda data: data.data)
            strategy = st.lists(item, max_size=3)
        case Fieldset() | Columns():
            strategy = st.just(msgspec.UNSET)
        case _:  # pragma: no cover
            raise NotImplementedError(
                f"No value strategy for component type '{component.type}'."
            )
    # hypothesis inference doesn't work with the invariant MutableComponentValue
    return strategy  # pyright: ignore[reportReturnType]


@st.composite
def component_with_data(
    draw: st.DrawFn, *, max_depth: int = 2
) -> tuple[AnyComponent, FormioData]:
    """
    Produce any supported component and valid data for it.

    The data holds a value for every component in the produced tree that has one. Layout
    components (fieldset, columns) don't have a value of their own, but the values of
    their (nested) children are included. Editgrid values are lists of items holding
    the values of the (nested) children.

    :param max_depth: Maximum nesting depth of container components.
    """
    component = draw(any_component(max_depth=max_depth))
    data = draw(_formio_data([component]))
    return component, data
