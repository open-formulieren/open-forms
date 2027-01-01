from pathlib import Path
from unittest import TestCase

import msgspec
from hypothesis import given, strategies as st

from .. import Checkbox, get_template_trace_context, supports_multiple
from ..base_component import FAQItem, PropertyTranslations, SupportedLanguage
from ..components.checkbox import CheckboxExtensions, CheckboxTranslatableProperties
from .helpers import ComponentAssertions, load_json
from .search_strategies import faq_item as st_faq_item, language_code_like, translations

TEST_FILES = Path(__file__).parent.resolve() / "files" / "checkbox"


class CheckboxTests(ComponentAssertions, TestCase):
    def test_loads_minimal_json_definition(self):
        component = load_json(TEST_FILES / "minimal.json")

        self.assertIsInstance(component, Checkbox)
        self.assertFalse(supports_multiple(component))

    def test_loads_full_json_definition(self):
        component = load_json(TEST_FILES / "full.json")

        self.assertIsInstance(component, Checkbox)
        self.assertFalse(supports_multiple(component))

    def test_roundtrip(self):
        self.assertRoundtripInvariant(TEST_FILES / "full.json")

    def test_render_templates(self):
        component = Checkbox(
            key="template",
            label="label template",
            description="description template",
            tooltip="tooltip template",
        )

        component.render_templates(do_render=lambda tpl: f"templated: {tpl}")

        self.assertEqual(component.label, "templated: label template")
        self.assertEqual(component.description, "templated: description template")
        self.assertEqual(component.tooltip, "templated: tooltip template")

    def test_template_testing(self):
        component = Checkbox(
            key="template",
            label="label",
            description="description",
            tooltip="tooltip",
        )
        attributes: set[str] = set()

        def do_parse(source: str) -> None:
            trace_context = get_template_trace_context()
            assert trace_context is not None
            attributes.add(trace_context.attribute)

        component.test_templates_with_trace(do_parse)

        self.assertEqual(attributes, {"label", "description", "tooltip"})

    def test_set_default_value(self):
        component = Checkbox(key="checkbox", label="Checkbox", default_value=False)

        with self.assertRaises(NotImplementedError):
            component.set_default_value(None)

    @given(
        language_code=...,
        translations=translations(CheckboxTranslatableProperties),
        faq_item=st_faq_item(with_translations=True),
    )
    def test_localize_assigns_translations_to_component(
        self,
        language_code: SupportedLanguage,
        translations: PropertyTranslations[CheckboxTranslatableProperties],
        faq_item: FAQItem,
    ):
        component = Checkbox(
            key="checkbox",
            label="untranslated",
            open_forms=CheckboxExtensions(translations=translations),
            faq_items=[faq_item],
        )
        expected_translations = translations.get(language_code, {})
        for property in expected_translations:
            setattr(component, property, "untranslated")
        assert faq_item.open_forms
        assert faq_item.open_forms.translations
        expected_faq_item_translations = faq_item.open_forms.translations.get(
            language_code, {}
        )

        component.localize(language_code, enabled=True)

        # check the component translations
        translated_properties = {
            prop: getattr(component, prop) for prop in expected_translations
        }
        self.assertEqual(translated_properties, expected_translations)
        # check the faq item translations
        translated_faq_item_properties = {
            prop: getattr(component.faq_items[0], prop)
            for prop in expected_faq_item_translations
        }
        self.assertEqual(translated_faq_item_properties, expected_faq_item_translations)

    @given(
        enabled=...,
        language_code=...,
        translations=st.one_of(
            [translations(CheckboxTranslatableProperties), st.just(msgspec.UNSET)]
        ),
        include_extensions=...,
        faq_item=...,
    )
    def test_localize_always_clears_metadata(
        self,
        enabled: bool,
        language_code: SupportedLanguage,
        translations: PropertyTranslations[CheckboxTranslatableProperties]
        | msgspec.UnsetType,
        include_extensions: bool,
        faq_item: FAQItem | None,
    ):
        component = Checkbox(key="checkbox", label="untranslated")
        if translations or include_extensions:
            component.open_forms = CheckboxExtensions(translations=translations)
        if faq_item is not None:
            component.faq_items = [faq_item]

        component.localize(language_code, enabled)

        if component.open_forms:
            self.assertIs(component.open_forms.translations, msgspec.UNSET)

        if faq_item is not None:
            if faq_item.open_forms:
                self.assertIs(faq_item.open_forms.translations, msgspec.UNSET)
            else:
                self.assertIs(faq_item.open_forms, msgspec.UNSET)

    @given(
        language_code=language_code_like(),
        translations=translations(CheckboxTranslatableProperties),
        faq_item=st_faq_item(with_translations=True),
    )
    def test_does_not_crash_for_unknown_language_codes(
        self,
        language_code: str,
        translations: PropertyTranslations[CheckboxTranslatableProperties],
        faq_item: FAQItem,
    ):
        component = Checkbox(
            key="checkbox",
            label="untranslated",
            open_forms=CheckboxExtensions(translations=translations),
            faq_items=[faq_item],
        )

        result = component.localize(language_code, enabled=True)  # pyright: ignore[reportArgumentType]

        self.assertIsNone(result)
