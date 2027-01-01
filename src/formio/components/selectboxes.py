from __future__ import annotations

import warnings
from collections.abc import Callable, Mapping, Sequence
from typing import Annotated, Literal, assert_never, override

import msgspec
from msgspec import Meta

from ..base_component import (
    BaseOpenFormsExtensions,
    Component,
    Conditional,
    Errors,
    FAQItem,
    FormioStruct,
    Option,
    Registration,
    SupportedLanguage,
    TranslatedErrors,
)
from ..templating import TestWithTrace
from ..typing import ComponentValue, Value

type SelectboxesValidatorKeys = Literal[
    "required", "minSelectedCount", "maxSelectedCount"
]

type SelectboxesTranslatableProperties = Literal["label", "description", "tooltip"]


class SelectboxesExtensions(BaseOpenFormsExtensions[SelectboxesTranslatableProperties]):
    data_src: Literal["manual", "variable", "referenceLists"] = "manual"
    # for variable
    items_expression: str | Mapping[str, object] | Sequence[Sequence[str]] = ""
    # for reference lists
    service: str = ""
    code: str = ""

    def __post_init__(self):
        match self.data_src:
            case "manual":
                pass
            case "variable":
                if not self.items_expression:
                    raise ValueError("You must provide an items expression.")
            case "referenceLists":
                # we'd rather hard fail here, but existing code handles this gracefully,
                # so for now we warn.
                if not (self.service and self.code):
                    warnings.warn(
                        "Service and list references are required.",
                        category=DeprecationWarning,
                        stacklevel=1,
                    )
            case _:  # pragma: no cover
                assert_never(self.data_src)


class SelectboxesValidate(FormioStruct):
    required: bool = False
    min_selected_count: Annotated[int, Meta(ge=1)] | msgspec.UnsetType = msgspec.UNSET
    max_selected_count: Annotated[int, Meta(ge=1)] | msgspec.UnsetType = msgspec.UNSET
    plugins: Sequence[str] = []


class Selectboxes(Component, tag="selectboxes"):
    clear_on_hide: bool = True
    conditional: Conditional | msgspec.UnsetType = msgspec.UNSET
    default_value: Mapping[str, bool] = {}
    description: str = ""
    errors: Errors[SelectboxesValidatorKeys] | msgspec.UnsetType = msgspec.UNSET
    faq_items: Sequence[FAQItem] = []
    hidden: bool = False
    is_sensitive_data: bool = False
    label: str
    open_forms: SelectboxesExtensions = msgspec.field(
        default_factory=SelectboxesExtensions
    )
    registration: Registration | msgspec.UnsetType = msgspec.UNSET
    show_in_email: bool = False
    show_in_pdf: bool = msgspec.field(name="showInPDF", default=True)
    show_in_summary: bool = True
    tooltip: str = ""
    translated_errors: (
        TranslatedErrors[SelectboxesValidatorKeys] | msgspec.UnsetType
    ) = msgspec.UNSET
    validate: SelectboxesValidate = msgspec.field(default_factory=SelectboxesValidate)
    values: Sequence[Option] = []
    """
    Either manually provided or set from variable/reference list.
    """

    @override
    def __post_init__(self):
        match self.open_forms.data_src:
            case "manual":
                pass
            case "variable" | "referenceLists":
                if self.values:
                    warnings.warn(
                        f"Select {self.key} manual values will be ignored.",
                        category=DeprecationWarning,
                        stacklevel=1,
                    )
                    # do not clear, as they may be assigned by dynamic evaluation on a
                    # dict that's then passed to msgspec
                    # self.values = []
            case _:  # pragma: no cover
                assert_never(self.open_forms.data_src)

        super().__post_init__()

        if not self.default_value and self.values:
            # if no default value is passed, derive it from the available options
            self.default_value = {
                option.value: False for option in self.values if option.value
            }

    @override
    def _process_default_value(
        self, value: ComponentValue, strict: bool = True
    ) -> Mapping[str, bool]:
        if not strict:
            raise NotImplementedError("selectboxes does not support prefill")

        # types are validated by msgspec
        assert isinstance(value, None | Mapping)
        return value  # pyright: ignore[reportReturnType]

    def render_templates(self, do_render: Callable[[str], str]) -> None:
        self.label = do_render(self.label)
        self.description = do_render(self.description)
        self.tooltip = do_render(self.tooltip)

        for option in self.values:
            option.label = do_render(option.label)

    def _test_templates(self, test_with_trace: TestWithTrace) -> None:
        test_with_trace(self.label, attribute="label")
        test_with_trace(self.description, attribute="description")
        test_with_trace(self.tooltip, attribute="tooltip")

        for option in self.values:
            test_with_trace(option.label, attribute="values")

    def matches_value(self, *, reference: Value, own: ComponentValue) -> bool:
        # Selectboxes need some special attention as we need to check whether the
        # value corresponding to the key ``compare_value`` is set to ``True`` in the
        # dictionary.
        #
        # Note that the own value is not guaranteed to be a dict, since hidden
        # selectboxes with clear on hide enabled will not have a value in their formio
        # data at all, at which point the ``is_hidden`` check falls back to the empty
        # string. See f600862dc82d770dfae8e6ceb2da088dba43e18d.
        if not own:
            return False

        assert isinstance(reference, str)
        # Mapping[str, bool] for the checked state of each option.
        assert isinstance(own, dict)
        result = own.get(reference, False)
        assert isinstance(result, bool)
        return result

    def localize(self, language_code: SupportedLanguage, enabled: bool) -> None:
        """
        Apply the translations for the requested language code to the component.
        """
        if extensions := self.open_forms:
            for prop, translation in extensions.iter_translations(
                language_code, enabled
            ):
                match prop:
                    case "label":
                        self.label = translation
                    case "description":
                        self.description = translation
                    case "tooltip":
                        self.tooltip = translation
                    case "placeholder":
                        self.placeholder = translation
                    case _:  # pragma: no cover
                        assert_never(prop)

        for item in self.faq_items:
            item.localize(language_code, enabled)

        for option in self.values:
            option.localize(language_code, enabled)
