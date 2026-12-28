from pathlib import Path
from unittest import TestCase

from hypothesis import given

from .. import (
    FormioConfig,
    FormioData,
    SoftRequiredErrors,
    get_template_trace_context,
    supports_multiple,
    to_python,
)
from ..visibility import is_hidden
from .helpers import ComponentAssertions, load_json

TEST_FILES = Path(__file__).parent.resolve() / "files" / "soft_required_errors"


class SoftRequiredErrorsTests(ComponentAssertions, TestCase):
    def test_loads_minimal_json_definition(self):
        component = load_json(TEST_FILES / "minimal.json")

        self.assertIsInstance(component, SoftRequiredErrors)
        self.assertFalse(supports_multiple(component))

    def test_loads_full_json_definition(self):
        component = load_json(TEST_FILES / "full.json")

        self.assertIsInstance(component, SoftRequiredErrors)
        self.assertFalse(supports_multiple(component))

    def test_roundtrip(self):
        self.assertRoundtripInvariant(TEST_FILES / "full.json")

    def test_render_templates(self):
        component = SoftRequiredErrors(
            key="template", html="html without templating support"
        )

        component.render_templates(do_render=lambda tpl: f"templated: {tpl}")

        self.assertEqual(component.html, "html without templating support")

    def test_template_testing(self):
        component = SoftRequiredErrors(key="template", html="<p>Hello there</p>")
        attributes: set[str] = set()

        def do_parse(source: str) -> None:
            trace_context = get_template_trace_context()
            assert trace_context is not None
            attributes.add(trace_context.attribute)

        component.test_templates_with_trace(do_parse)

        self.assertEqual(attributes, set())

    @given(hidden=...)
    def test_soft_required_errors_is_never_hidden(self, hidden: bool):
        component_dict = to_python(
            SoftRequiredErrors(key="softRequired", html="<p>errors</p>")
        )
        component_dict["hidden"] = hidden
        config = FormioConfig(name="<test>", components=[component_dict])

        result = is_hidden(config["softRequired"], FormioData(), config)

        self.assertFalse(result)
