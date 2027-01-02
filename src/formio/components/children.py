from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Literal, assert_never

import msgspec

from ..base_component import (
    BaseOpenFormsExtensions,
    Component,
    Conditional,
    FAQItem,
    Registration,
    SupportedLanguage,
)
from ..templating import TestWithTrace

type ChildrenTranslatableProperties = Literal["label", "description", "tooltip"]

ChildrenExtensions = BaseOpenFormsExtensions[ChildrenTranslatableProperties]


class Children(Component, tag="children"):
    clear_on_hide: bool = True
    conditional: Conditional | msgspec.UnsetType = msgspec.UNSET
    description: str = ""
    enable_selection: bool = False
    faq_items: Sequence[FAQItem] = []
    hidden: bool = False
    is_sensitive_data: Literal[True] = True
    label: str
    open_forms: ChildrenExtensions | msgspec.UnsetType = msgspec.UNSET
    registration: Registration | msgspec.UnsetType = msgspec.UNSET
    tooltip: str = ""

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
