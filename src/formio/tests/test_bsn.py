from datetime import date, datetime, time
from pathlib import Path
from unittest import TestCase

import msgspec
from hypothesis import given, strategies as st

from .. import BSN, get_template_trace_context, supports_multiple
from ..base_component import FAQItem, PropertyTranslations, SupportedLanguage
from ..components.bsn import BSNExtensions, BSNTranslatableProperties
from .helpers import ComponentAssertions, load_json
from .search_strategies import faq_item as st_faq_item, language_code_like, translations

TEST_FILES = Path(__file__).parent.resolve() / "files" / "bsn"


class BSNTests(ComponentAssertions, TestCase):
    def test_loads_minimal_json_definition(self):
        component = load_json(TEST_FILES / "minimal.json")

        self.assertIsInstance(component, BSN)
        self.assertTrue(supports_multiple(component))

    def test_loads_full_json_definition(self):
        component = load_json(TEST_FILES / "full.json")

        self.assertIsInstance(component, BSN)
        self.assertTrue(supports_multiple(component))

    def test_roundtrip(self):
        self.assertRoundtripInvariant(TEST_FILES / "full.json")

    def test_cannot_initialize_with_nonsense_default_value(self):
        with self.assertRaises(ValueError):
            BSN(key="bsn", label="BSN", multiple=False, default_value=[])

        with self.assertRaises(ValueError):
            BSN(key="bsn", label="BSN", multiple=True, default_value="")

    @given(multiple=...)
    def test_render_templates(self, multiple: bool):
        component = BSN(
            key="template",
            multiple=multiple,
            label="label template",
            description="description template",
            tooltip="tooltip template",
            default_value=["default_value template"]
            if multiple
            else "default_value template",
        )

        component.render_templates(do_render=lambda tpl: f"templated: {tpl}")

        self.assertEqual(component.label, "templated: label template")
        self.assertEqual(component.description, "templated: description template")
        self.assertEqual(component.tooltip, "templated: tooltip template")
        self.assertEqual(
            component.default_value,
            ["templated: default_value template"]
            if multiple
            else "templated: default_value template",
        )

    @given(multiple=...)
    def test_template_testing(self, multiple: bool):
        default_value = "{{ foo }}"
        component = BSN(
            key="template",
            label="label",
            description="description",
            tooltip="tooltip",
            multiple=multiple,
            default_value=[default_value] if multiple else default_value,
        )
        attributes: set[str] = set()
        default_value_templates: set[str] = set()

        def do_parse(source: str) -> None:
            trace_context = get_template_trace_context()
            assert trace_context is not None
            attributes.add(trace_context.attribute)
            if trace_context.attribute == "default_value":
                default_value_templates.add(source)

        component.test_templates_with_trace(do_parse)

        self.assertEqual(
            attributes, {"label", "description", "tooltip", "default_value"}
        )
        self.assertEqual(default_value_templates, {"{{ foo }}"})

    def test_validates_multiple_and_default_value(self):
        with (
            self.subTest(multiple=True, default_value="string"),
            self.assertRaises(ValueError),
        ):
            BSN(
                key="invalid",
                label="Invalid",
                multiple=True,
                default_value="000000000",
            )

        with (
            self.subTest(multiple=False, default_value="list"),
            self.assertRaises(ValueError),
        ):
            BSN(
                key="invalid",
                label="Invalid",
                multiple=False,
                default_value=["000000000"],
            )

    @given(multiple=..., value=st.text(min_size=9, max_size=9, alphabet="0123456789"))
    def test_set_default_value(self, multiple: bool, value: str):
        component = BSN(
            key="bsn",
            label="BSN",
            multiple=multiple,
            default_value=[] if multiple else "",
        )
        new_default_value = [value] if multiple else value

        component.set_default_value(new_default_value)

        self.assertEqual(component.default_value, new_default_value)

    @given(multiple=..., value=st.text(min_size=9, max_size=9, alphabet="0123456789"))
    def test_set_default_value_empty(self, multiple: bool, value: str):
        component = BSN(
            key="bsn",
            label="BSN",
            multiple=multiple,
            default_value=[value] if multiple else value,
        )

        component.set_default_value(None)

        self.assertEqual(component.default_value, [] if multiple else "")

    @given(multiple=..., value=...)
    def test_it_does_not_crash_with_wrong_default_value_data_type(
        self,
        multiple: bool,
        value: None | date | datetime | time | int | bool,
    ):
        original_default_value = [] if multiple else ""
        component = BSN(
            key="bsn",
            label="BSN",
            multiple=multiple,
            default_value=original_default_value,
        )
        new_default_value = [value] if multiple else value

        component.set_default_value(new_default_value)

        self.assertEqual(component.default_value, original_default_value)

    @given(
        language_code=...,
        translations=translations(BSNTranslatableProperties),
        faq_item=st_faq_item(with_translations=True),
    )
    def test_localize_assigns_translations_to_component(
        self,
        language_code: SupportedLanguage,
        translations: PropertyTranslations[BSNTranslatableProperties],
        faq_item: FAQItem,
    ):
        component = BSN(
            key="bsn",
            label="untranslated",
            open_forms=BSNExtensions(translations=translations),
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
            [translations(BSNTranslatableProperties), st.just(msgspec.UNSET)]
        ),
        include_extensions=...,
        faq_item=...,
    )
    def test_localize_always_clears_metadata(
        self,
        enabled: bool,
        language_code: SupportedLanguage,
        translations: PropertyTranslations[BSNTranslatableProperties]
        | msgspec.UnsetType,
        include_extensions: bool,
        faq_item: FAQItem | None,
    ):
        component = BSN(key="bsn", label="untranslated")
        if translations or include_extensions:
            component.open_forms = BSNExtensions(translations=translations)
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
        translations=translations(BSNTranslatableProperties),
        faq_item=st_faq_item(with_translations=True),
    )
    def test_does_not_crash_for_unknown_language_codes(
        self,
        language_code: str,
        translations: PropertyTranslations[BSNTranslatableProperties],
        faq_item: FAQItem,
    ):
        component = BSN(
            key="bsn",
            label="untranslated",
            open_forms=BSNExtensions(translations=translations),
            faq_items=[faq_item],
        )

        result = component.localize(language_code, enabled=True)  # pyright: ignore[reportArgumentType]

        self.assertIsNone(result)
