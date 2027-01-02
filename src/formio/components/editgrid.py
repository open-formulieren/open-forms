from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Literal, assert_never

import msgspec

from ..base_component import (
    BaseOpenFormsExtensions,
    Component,
    FAQItem,
    FormioStruct,
    SupportedLanguage,
)
from ..templating import TestWithTrace

type EditGridValidatorKeys = Literal["required", "maxLength"]

type EditGridTranslatableProperties = Literal[
    "label",
    "description",
    "tooltip",
    "groupLabel",
    "addAnother",
    "removeRow",
    "saveRow",
]

EditGridExtensions = BaseOpenFormsExtensions[EditGridTranslatableProperties]


class EditGridValidate(FormioStruct):
    required: bool = False
    max_length: int | msgspec.UnsetType = msgspec.UNSET


class EditGrid(Component, tag="editgrid"):
    add_another: str = ""
    clear_on_hide: bool = True
    # added in __init__.py because of circular import challenges
    # components: Sequence[AnyComponentSchema]
    # conditional is not yet supported, see #2537
    # no default_value - can't be set in the builder, nor is prefill supported
    description: str = ""
    disable_adding_removing_rows: bool = False
    faq_items: Sequence[FAQItem] = []
    group_label: str
    hidden: bool = False
    hide_label: bool = False
    is_sensitive_data: bool = False
    label: str
    open_forms: EditGridExtensions | msgspec.UnsetType = msgspec.UNSET
    remove_row: str = ""
    save_row: str = ""
    tooltip: str = ""
    validate: EditGridValidate = msgspec.field(default_factory=EditGridValidate)

    def render_templates(self, do_render: Callable[[str], str]) -> None:
        self.label = do_render(self.label)
        self.description = do_render(self.description)
        self.group_label = do_render(self.group_label)
        self.tooltip = do_render(self.tooltip)

    def _test_templates(self, test_with_trace: TestWithTrace) -> None:
        test_with_trace(self.label, attribute="label")
        test_with_trace(self.description, attribute="description")
        test_with_trace(self.group_label, attribute="group_label")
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
                    case "groupLabel":
                        self.group_label = translation
                    case "addAnother":
                        self.add_another = translation
                    case "saveRow":
                        self.save_row = translation
                    case "removeRow":
                        self.remove_row = translation
                    case _:  # pragma: no cover
                        assert_never(prop)

        for item in self.faq_items:
            item.localize(language_code, enabled)
