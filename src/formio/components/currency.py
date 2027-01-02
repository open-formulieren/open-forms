from __future__ import annotations

from collections.abc import Callable, Sequence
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
    Registration,
    SupportedLanguage,
    TranslatedErrors,
)
from ..templating import TestWithTrace
from ..typing import ComponentValue

type CurrencyValidatorKeys = Literal["required", "min", "max"]

type CurrencyTranslatableProperties = Literal["label", "description", "tooltip"]

CurrencyExtensions = BaseOpenFormsExtensions[CurrencyTranslatableProperties]


class CurrencyValidate(FormioStruct):
    required: bool = False
    min: float | None = None
    max: float | None = None
    plugins: Sequence[str] = []


class Currency(Component, tag="currency"):
    allow_negative: bool = False
    clear_on_hide: bool = True
    conditional: Conditional | msgspec.UnsetType = msgspec.UNSET
    currency: Literal["EUR"] = "EUR"
    decimal_limit: Annotated[int, Meta(ge=0, le=10)] | msgspec.UnsetType = msgspec.UNSET
    default_value: float | None = None
    description: str = ""
    errors: Errors[CurrencyValidatorKeys] | msgspec.UnsetType = msgspec.UNSET
    faq_items: Sequence[FAQItem] = []
    hidden: bool = False
    is_sensitive_data: bool = False
    label: str
    open_forms: CurrencyExtensions | msgspec.UnsetType = msgspec.UNSET
    registration: Registration | msgspec.UnsetType = msgspec.UNSET
    show_in_email: bool = False
    show_in_pdf: bool = msgspec.field(name="showInPDF", default=True)
    show_in_summary: bool = True
    tooltip: str = ""
    translated_errors: TranslatedErrors[CurrencyValidatorKeys] | msgspec.UnsetType = (
        msgspec.UNSET
    )
    validate: CurrencyValidate = msgspec.field(default_factory=CurrencyValidate)

    @override
    def _process_default_value(
        self, value: ComponentValue, strict: bool = True
    ) -> int | float | None:
        if not strict:
            raise NotImplementedError("currency does not support prefill")
        assert isinstance(value, int | float | None)
        return value

    def render_templates(self, do_render: Callable[[str], str]) -> None:
        self.label = do_render(self.label)
        self.description = do_render(self.description)
        self.tooltip = do_render(self.tooltip)

    def _test_templates(self, test_with_trace: TestWithTrace) -> None:
        test_with_trace(self.label, attribute="label")
        test_with_trace(self.description, attribute="description")
        test_with_trace(self.tooltip, attribute="tooltip")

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
