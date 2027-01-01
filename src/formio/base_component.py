"""
Base building blocks for Formio component type definitions.
"""

from __future__ import annotations

from abc import ABCMeta, abstractmethod
from collections.abc import (
    Callable,
    Iterator,
    Mapping,
    MutableMapping,
    Sequence,
)
from typing import (
    TYPE_CHECKING,
    Annotated,
    ClassVar,
    Literal,
    Protocol,
    TypeVar,
    assert_never,
    dataclass_transform,
)

import msgspec
import structlog
from typing_extensions import TypeIs

from .templating import TestWithTrace, trace
from .typing import ComponentValue, Value

if TYPE_CHECKING:
    from .components import AnyComponent

logger = structlog.stdlib.get_logger(__name__)


@dataclass_transform(kw_only_default=True)
class FormioStructMeta(msgspec.StructMeta):
    """
    Configure the behaviour of nested structs inside formio component definitions.

    * Enforce keywords-only behaviour to improve readability.
    * Set up renaming between camelCase and snake_case.
    """

    def __new__(mcls, name, bases, namespace, **struct_config):
        struct_config.setdefault("rename", "camel")
        struct_config["kw_only"] = True
        return super().__new__(mcls, name, bases, namespace, **struct_config)


@dataclass_transform(kw_only_default=True)
class ComponentMeta(FormioStructMeta, ABCMeta):
    """
    Configure the behaviour of the :class:`Component` base class.

    The metaclass avoids having to repeat a bunch of keyword arguments when defining
    msgspec structs that inherit from the base component. In particular, we establish:

    * The ``type`` property (in JSON) is used for the discriminated union to figure out
      which component class to use. This maps to the ``tag`` concept in msgspec structs.
    * JSON typically uses camelCase, while python uses snake_case, so we set up a
      default rename.
    * Forbid positional arguments - many components have 15+ properties with the same
      types being present - enforcing keyword arguments helps readability and makes
      things more explicit.
    * Finally, for every concrete component type, ensure that we can also access it as
      the ``component.type`` attribute, which is quite useful for logging/debugging.
    """

    def __new__(mcls, name, bases, namespace, **struct_config):
        tag: str | None = struct_config.get("tag")
        cls = super().__new__(mcls, name, bases, namespace, **struct_config)
        if tag:
            assert isinstance(tag, str)
            assert issubclass(cls, Component)
            cls.type = tag
        return cls


type Key = Annotated[str, msgspec.Meta(pattern=r"^(\w|\w[\w.\-]*\w)$")]
type MaybeEmptyKey = Annotated[str, msgspec.Meta(pattern=r"(^(\w|\w[\w.\-]*\w)$)|(^$)")]


class Component(msgspec.Struct, tag_field="type", metaclass=ComponentMeta):
    """
    Base structure that any Formio component must satisfy.

    Some (layout) components don't have a label - for something label-like, we fall back
    to the key which must always be defined.
    """

    id: str = ""
    """
    Unique component identifier, within the configuration.

    Not relevant for the backend at all, hence the empty default value, but it is used
    as input for the React ``key`` in the renderer.
    """
    key: Key
    """
    The 'address' of the component.

    In Open Forms, unique across an entire form, but not in pure Formio.js (editgrid
    children may have a duplicated key). Together with the namespace from editgrids,
    this does make up unique addresses.
    """
    type: ClassVar[str] = "unknown"  # set by metaclass
    """
    The component type from the msgspec tag exposed as an attribute.

    Set through :class:`ComponentMeta` for each concrete component type class.
    """

    def __post_init__(self):
        # validate the possible interaction of default value with other attributes, like
        # ``multiple``
        if hasattr(self, "default_value"):
            self._process_default_value(self.default_value, strict=True)

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(key={self.key!r})"

    def get_label(self) -> str:
        return getattr(self, "label", "") or self.key

    def iter_children(self) -> Iterator[tuple[AnyComponent, str]]:
        """
        Return an iterator producing child components of this component.

        The iterator value is a tuple of ``(component, namespace)`` so that edit grid
        namespaces can be properly passed along.
        """
        yield from ()

    def _process_default_value(
        self,
        value: ComponentValue,
        strict: bool = True,
    ) -> ComponentValue | msgspec.UnsetType:
        """
        Given a candidate value for ``default_value``, process/normalize it.

        This is called through :meth:`set_default_value` and :meth:`__post_init__`, if
        the component has a ``default_value`` attribute. The former is called in lax
        mode and should be robust, as it may receive prefill data that doesn't properly
        comply with the expected datatypes. When called from the ``__post_init__``, it's
        called in strict mode and invalid/unexpected value types should raise a
        ``ValueError``.
        """
        raise NotImplementedError(
            f"Component type '{type(self)}' must implement '_process_default_value."
        )

    def set_default_value(self, value: ComponentValue) -> None:
        """
        Set the component default value.

        Typically invoked from the prefill machinery which currently still operates on
        the default value, but should eventually switch to just populating the variables
        instead.

        Note that the value can pretty much be any type, including types that aren't
        compatible with the component. The component must be resilient to this, as
        broken data can seep in from external systems and form misconfiguration by
        (functional) administrators.
        """
        if not hasattr(self, "default_value"):
            return

        if (
            default_value := self._process_default_value(value, strict=False)
        ) is msgspec.UNSET:
            log = logger.bind(component=self.type, value=value)
            if supports_multiple(self):
                log = log.bind(multiple=self.multiple)
            log.warning("received_invalid_default_value")
            return

        self.default_value = default_value

    @abstractmethod
    def render_templates(self, do_render: Callable[[str], str]) -> None:
        """
        Render all attributes that support templating.

        Given a callback for the actual template evaluation, invoke it for each
        attribute of the component that may hold a template string.
        """
        raise NotImplementedError(
            f"Component type '{type(self)}' must implement 'render_templates'"
        )

    @abstractmethod
    def _test_templates(self, test_with_trace: TestWithTrace) -> None:
        """
        Parse/test template expressions of all attributes that support templating.

        This method should not be called directly, but rather implemented by each
        concrete component struct.

        :param test_with_trace: A callable that expects the template source and an
          attribute name describing the location of the template source.
        """
        raise NotImplementedError(
            f"Component type '{type(self)}' must implement '_test_templates'"
        )

    def test_templates_with_trace(self, do_parse: Callable[[str], object]) -> None:
        """
        Parse all attributes that support templating.

        Given a callback for the actual template parsing, invoke it for each attribute
        of the component that may hold a template string, while ensuring it's wrapped
        in a trace context for useful error reporting/diagnostics.
        """

        def _test_with_trace(source: str, *, attribute: str):
            with trace(component=self, attribute=attribute):
                do_parse(source)

        self._test_templates(_test_with_trace)

    @abstractmethod
    def localize(self, language_code: SupportedLanguage, enabled: bool) -> None:
        """
        Apply the translations for the requested language code to the component.

        Components should implement this in a type-safe manner to make sure that:

        * no translatable properties are forgotten/skipped.
        * the exact types of the properties are kept - some attributes may be a ``str``
          subclass that contains additional metadata.

        See :meth:`BaseOpenFormsExtensions.iter_translations` for type-safe iteration
        of the translatable properties, best combined with a ``match`` handler for the
        properties.

        :param language_code: the language code to extract the translations for and
          apply on the component. Typically you'll want to assign the translatable
          properties.
        """
        raise NotImplementedError(
            f"Component type '{type(self)}' must implement 'localize'"
        )

    def matches_value(self, *, reference: Value, own: ComponentValue) -> bool:
        """
        Check whether the reference value matches the own value.

        A value match is defined as:

        * having the same value for single-value components.
        * being present in the collection of values for multi-value components.

        Specific component types can override this for specialized semantics.

        This matches formio's :type:`formio.typing.Conditional` semantics.

        :param reference: the value acting as the comparison value of the component's
          current value. It must always be a scalar - collections are not supported.
        :param own: the current value of the component.
        :returns: A boolean indicating whether there's a match or not.
        """

        # by default, a match for components that are multi-value is found when the
        # reference value is present in the current value
        if supports_multiple(self) and self.multiple:
            assert isinstance(own, Sequence) and not isinstance(own, str)
            return reference in own

        # by default, do an equality check
        return own == reference


class MultipleComponent(Protocol):
    multiple: bool


def supports_multiple(component: Component) -> TypeIs[MultipleComponent]:  # pyright: ignore[reportGeneralTypeIssues]
    # the protocol nicely narrows down the union at call sites, but results in a type
    # error here in this function definition... :(
    # Defining MultipleComponent as a subclass of ``Component`` leads to ugly union
    # types at call sites and seems to end up in nominal typing rather than structural
    # typing :sadge:.
    return hasattr(component, "multiple")


class FormioStruct(msgspec.Struct, metaclass=FormioStructMeta):
    """
    Base struct that applies camel case conversion and only accepts keyword arguments.
    """


class Conditional(FormioStruct):
    """
    Conditional visibility configuration (aka "frontend logic").

    The ``None``/``null`` is not in line with the frontend types, but ``undefined``
    does not exist in Python, so these have been historically saved to the DB as
    ``null``.

    Note however that formio at runtime uses ``null`` (!).
    """

    show: bool | None = None
    when: MaybeEmptyKey | None = None
    # formio defaults to empty string - make sure the renderer has the same behaviour
    # if this is changed here
    eq: str | bool | int | float | None = ""


type SupportedLanguage = Literal["nl", "en"]

type Errors[KT: str] = MutableMapping[KT, str]

type TranslatedErrors[KT: str] = MutableMapping[SupportedLanguage, Errors[KT]]

P = TypeVar("P", bound=str)  # needs to be defined for msgspec

type PropertyTranslations[P] = Mapping[SupportedLanguage, Mapping[P, str]]


class TranslationsMixin[P]:
    translations: PropertyTranslations[P] | msgspec.UnsetType = msgspec.UNSET

    def iter_translations(
        self, language_code: SupportedLanguage, enabled: bool
    ) -> Iterator[tuple[P, str]]:
        """
        Yield the configured translations of the requested language code.

        Only non-empty translations are yielded.

        The generator is one-time use, at the end the translations metadata is cleared
        to avoid it being serialized/leaking to the frontend.

        :param language_code: the language code to extract the translations for and
          apply on the component. Typically you'll want to assign the translatable
          properties.
        :param enabled: flag to enable or disable real translation machinery.
          Translations are only yielded when enabled is ``True``, otherwise only the
          cleanup will be invoked.
        """
        if self.translations is msgspec.UNSET:
            return

        translations = self.translations.get(language_code)
        if translations is not None and enabled:
            for property, translation in translations.items():
                if not translation:
                    continue
                yield property, translation

        # always drop translation meta information at the end to avoid leaking it
        self.translations = msgspec.UNSET


class BaseOpenFormsExtensions[P](TranslationsMixin[P], FormioStruct):
    translations: PropertyTranslations[P] | msgspec.UnsetType = msgspec.UNSET
    """
    Field properties that can be translated server-side.

    Translation machinery also passes them through the sandboxed template engine.

    Note that this property is not optional in the TS types, but for DX reasons we make
    it optional in the backend as it cuts down on boilerplate.
    """


class Prefill(FormioStruct):
    """
    Component-level prefill settings.

    When plugin and attribute are empty strings, prefill is not configured.
    """

    plugin: str
    attribute: str
    identifier_role: Literal["main", "authorizee"] = "main"


class Registration(FormioStruct):
    attribute: str


# Structs for radio, selectboxes, select...

type OptionTranslatableProperties = Literal["label", "description"]
type OptionTranslations = PropertyTranslations[OptionTranslatableProperties]


class OptionExtensions(TranslationsMixin[OptionTranslatableProperties], FormioStruct):
    translations: OptionTranslations | msgspec.UnsetType = msgspec.UNSET


class Option(FormioStruct):
    value: str
    label: str
    description: str = ""
    open_forms: OptionExtensions | msgspec.UnsetType = msgspec.UNSET

    def localize(self, language_code: SupportedLanguage, enabled: bool) -> None:
        """
        Apply the translations for the requested language code to the component.
        """
        if not (extensions := self.open_forms):
            return

        for prop, translation in extensions.iter_translations(language_code, enabled):
            match prop:
                case "label":
                    self.label = translation
                case "description":
                    self.description = translation
                case _:  # pragma: no cover
                    assert_never(prop)

        # always drop extension meta information at the end to avoid leaking it
        self.open_forms = msgspec.UNSET


# Structs for FAQ items, which support translations as well

type FAQItemTranslatableProperties = Literal["label", "content"]
type FAQItemTranslations = PropertyTranslations[FAQItemTranslatableProperties]


class FAQItemExtensions(TranslationsMixin[FAQItemTranslatableProperties], FormioStruct):
    translations: FAQItemTranslations | msgspec.UnsetType = msgspec.UNSET


class FAQItem(FormioStruct):
    id: str
    label: str
    content: str
    open_forms: FAQItemExtensions | msgspec.UnsetType = msgspec.UNSET

    def localize(self, language_code: SupportedLanguage, enabled: bool) -> None:
        """
        Apply the translations for the requested language code to the component.
        """
        if not (extensions := self.open_forms):
            return

        for prop, translation in extensions.iter_translations(language_code, enabled):
            match prop:
                case "label":
                    self.label = translation
                case "content":
                    self.content = translation
                case _:  # pragma: no cover
                    assert_never(prop)
