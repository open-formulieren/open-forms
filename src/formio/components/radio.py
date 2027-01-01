from __future__ import annotations

import warnings
from collections.abc import Callable, Mapping, Sequence
from typing import Literal, assert_never, override

import msgspec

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
from ..typing import ComponentValue

type RadioValidatorKeys = Literal["required"]

type RadioTranslatableProperties = Literal["label", "description", "tooltip"]


class RadioExtensions(BaseOpenFormsExtensions[RadioTranslatableProperties]):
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


class RadioValidate(FormioStruct):
    required: bool = False
    plugins: Sequence[str] = []


class Radio(Component, tag="radio"):
    clear_on_hide: bool = True
    conditional: Conditional | msgspec.UnsetType = msgspec.UNSET
    default_value: str = ""
    description: str = ""
    errors: Errors[RadioValidatorKeys] | msgspec.UnsetType = msgspec.UNSET
    faq_items: Sequence[FAQItem] = []
    hidden: bool = False
    is_sensitive_data: bool = False
    label: str
    open_forms: RadioExtensions = msgspec.field(default_factory=RadioExtensions)
    registration: Registration | msgspec.UnsetType = msgspec.UNSET
    show_in_email: bool = False
    show_in_pdf: bool = msgspec.field(name="showInPDF", default=True)
    show_in_summary: bool = True
    tooltip: str = ""
    translated_errors: TranslatedErrors[RadioValidatorKeys] | msgspec.UnsetType = (
        msgspec.UNSET
    )
    validate: RadioValidate = msgspec.field(default_factory=RadioValidate)
    values: Sequence[Option] = []
    """
    Either manually provided or set from variable/reference list.
    """

    @override
    def __post_init__(self):
        super().__post_init__()

        match self.open_forms.data_src:
            case "manual":
                pass
            case "variable" | "referenceLists":
                if self.values:
                    warnings.warn(
                        f"Radio {self.key} manual values will be ignored.",
                        category=DeprecationWarning,
                        stacklevel=1,
                    )
                    # do not clear, as they may be assigned by dynamic evaluation on a
                    # dict that's then passed to msgspec
                    # self.values = []
            case _:  # pragma: no cover
                assert_never(self.open_forms.data_src)

    @override
    def _process_default_value(
        self, value: ComponentValue, strict: bool = True
    ) -> str | msgspec.UnsetType:
        match value:
            case str():
                return value
            case None if not strict:
                return ""
            case _:
                assert not strict
                return msgspec.UNSET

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
                    case _:  # pragma: no cover
                        assert_never(prop)

        for item in self.faq_items:
            item.localize(language_code, enabled)

        for option in self.values:
            option.localize(language_code, enabled)
