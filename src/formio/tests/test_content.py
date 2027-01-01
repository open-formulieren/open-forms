from pathlib import Path
from unittest import TestCase

import msgspec
from hypothesis import given, strategies as st

from .. import Content, get_template_trace_context, supports_multiple
from ..base_component import PropertyTranslations, SupportedLanguage
from ..components.content import (
    ContentExtensions,
    ContentHTML,
    ContentTranslatableProperties,
)
from .helpers import ComponentAssertions, load_json
from .search_strategies import language_code_like, translations

TEST_FILES = Path(__file__).parent.resolve() / "files" / "content"


class ContentTests(ComponentAssertions, TestCase):
    def test_loads_minimal_json_definition(self):
        component = load_json(TEST_FILES / "minimal.json")

        self.assertIsInstance(component, Content)
        self.assertFalse(supports_multiple(component))

    def test_loads_full_json_definition(self):
        component = load_json(TEST_FILES / "full.json")

        self.assertIsInstance(component, Content)
        self.assertFalse(supports_multiple(component))

    def test_roundtrip(self):
        self.assertRoundtripInvariant(TEST_FILES / "full.json")

    def test_render_templates(self):
        component = Content(key="template", html=ContentHTML("html template"))

        component.render_templates(do_render=lambda tpl: f"templated: {tpl}")

        self.assertEqual(component.html, "templated: html template")

    def test_template_testing(self):
        component = Content(key="template", html=ContentHTML("<p>Hello there</p>"))
        attributes: set[str] = set()

        def do_parse(source: str) -> None:
            trace_context = get_template_trace_context()
            assert trace_context is not None
            attributes.add(trace_context.attribute)

        component.test_templates_with_trace(do_parse)

        self.assertEqual(attributes, {"html"})

    @given(
        language_code=...,
        translations=translations(ContentTranslatableProperties),
    )
    def test_localize_assigns_translations_to_component(
        self,
        language_code: SupportedLanguage,
        translations: PropertyTranslations[ContentTranslatableProperties],
    ):
        component = Content(
            key="content",
            html=ContentHTML("untranslated"),
            open_forms=ContentExtensions(translations=translations),
        )
        expected_translations = translations.get(language_code, {})
        for property in expected_translations:
            value = (
                ContentHTML("untranslated") if property == "html" else "untranslated"
            )
            setattr(component, property, value)

        component.localize(language_code, enabled=True)

        # check the component translations
        translated_properties = {
            prop: getattr(component, prop) for prop in expected_translations
        }
        self.assertEqual(translated_properties, expected_translations)

    @given(
        enabled=...,
        language_code=...,
        translations=st.one_of(
            [translations(ContentTranslatableProperties), st.just(msgspec.UNSET)]
        ),
        include_extensions=...,
    )
    def test_localize_always_clears_metadata(
        self,
        enabled: bool,
        language_code: SupportedLanguage,
        translations: PropertyTranslations[ContentTranslatableProperties]
        | msgspec.UnsetType,
        include_extensions: bool,
    ):
        component = Content(key="content", html=ContentHTML("untranslated"))
        if translations or include_extensions:
            component.open_forms = ContentExtensions(translations=translations)

        component.localize(language_code, enabled)

        if component.open_forms:
            self.assertIs(component.open_forms.translations, msgspec.UNSET)

    @given(
        language_code=language_code_like(),
        translations=translations(ContentTranslatableProperties),
    )
    def test_does_not_crash_for_unknown_language_codes(
        self,
        language_code: str,
        translations: PropertyTranslations[ContentTranslatableProperties],
    ):
        component = Content(
            key="content",
            html=ContentHTML("untranslated"),
            open_forms=ContentExtensions(translations=translations),
        )

        result = component.localize(language_code, enabled=True)  # pyright: ignore[reportArgumentType]

        self.assertIsNone(result)
