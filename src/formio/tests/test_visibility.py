from unittest import TestCase

from hypothesis import assume, example, given, strategies as st

from .. import (
    AnyComponent,
    File,
    FormioConfig,
    FormioData,
    Option,
    Selectboxes,
    TextField,
    to_python,
)
from ..base_component import Conditional, supports_multiple
from ..components.file import FileOptions
from ..visibility import is_hidden
from .search_strategies import component_with_data, formio_key


class VisibilityTests(TestCase):
    REFERENCE = TextField(key="reference", label="Reference", default_value="a default")

    @given(reference_and_data=component_with_data(max_depth=1), show=...)
    def test_conditional_matches_value_and_results_in_hidden_component(
        self, reference_and_data: tuple[AnyComponent, FormioData], show: bool
    ):
        expected_hidden = not show
        reference, data = reference_and_data
        assume(reference.key != "dummy" and reference.type != "file")
        # the ``eq`` must not be None for the conditional to take effect
        reference_value = data.get(reference.key, None)
        if supports_multiple(reference) and reference.multiple:
            assert isinstance(reference_value, list)
            # validated against our own renderer behaviour - an empty multi-value field
            # does not match the empty string reference value
            if not reference_value:
                expected_hidden = show
            reference_value = reference_value[0] if reference_value else ""
        assume(reference_value is not None)
        is_supported_primitive = isinstance(reference_value, int | float | str | bool)
        assume(is_supported_primitive)
        assert is_supported_primitive

        component = TextField(
            key="dummy",
            label="Dummy",
            hidden=False,
            conditional=Conditional(
                show=show,
                when=reference.key,
                eq=reference_value,
            ),
        )
        config = FormioConfig(
            name="<test>",
            components=to_python([reference, component]),
        )

        result = is_hidden(component, data, config)

        self.assertEqual(result, expected_hidden)

    @given(
        hidden=...,
        show=st.one_of(st.none(), st.booleans()),
        when=st.one_of(st.none(), formio_key(), st.just(""), st.just(REFERENCE.key)),
        eq=st.one_of(
            st.none(),
            st.booleans(),
            st.integers(),
            st.floats(allow_infinity=False, allow_nan=False),
            st.text(alphabet=st.characters(codec="utf-8", blacklist_characters="\x00")),
            st.just("a default"),
        ),
    )
    @example(hidden=True, show="", when=None, eq="")  # Sentry 326223
    def test_conditional_resiliency(
        self,
        hidden: bool,
        show: None | bool,
        when: None | str,
        eq: None | bool | int | float | str,  # noqa: PYI041
    ):
        component = TextField(
            key="someComponent",
            label="Dummy",
            hidden=hidden,
            conditional=Conditional(
                show=show,
                when=when,
                eq=eq,
            ),
        )
        config = FormioConfig(
            name="<test>",
            components=to_python([self.REFERENCE, component]),
        )

        result = is_hidden(component, FormioData({"reference": "a default"}), config)

        self.assertIsInstance(result, bool)


class SelectboxesReferenceVisibilityTests(TestCase):
    SELECTBOXES = Selectboxes(
        key="selectBoxes",
        label="Select boxes",
        values=[Option(value="a", label="A"), Option(value="b", label="B")],
    )

    def test_is_visible_when_selected(self):
        component = TextField(
            key="textfield",
            label="Text",
            conditional=Conditional(show=True, when="selectBoxes", eq="a"),
        )
        data = FormioData({"selectBoxes": {"a": True, "b": False}})
        config = FormioConfig(
            name="<test>", components=to_python([self.SELECTBOXES, component])
        )

        result = is_hidden(component, data, config)

        self.assertFalse(result)

    def test_is_hidden_when_selected(self):
        component = TextField(
            key="textfield",
            label="Text",
            conditional=Conditional(show=False, when="selectBoxes", eq="a"),
        )
        data = FormioData({"selectBoxes": {"a": True, "b": False}})
        config = FormioConfig(
            name="<test>", components=to_python([self.SELECTBOXES, component])
        )

        result = is_hidden(component, data, config)

        self.assertTrue(result)

    def test_is_hidden_when_not_selected(self):
        component = TextField(
            key="textfield",
            label="Text",
            conditional=Conditional(show=True, when="selectBoxes", eq="a"),
        )
        data = FormioData({"selectBoxes": {"a": False, "b": False}})
        config = FormioConfig(
            name="<test>", components=to_python([self.SELECTBOXES, component])
        )

        result = is_hidden(component, data, config)

        self.assertTrue(result)

    def test_is_visible_when_not_selected(self):
        component = TextField(
            key="textfield",
            label="Text",
            conditional=Conditional(show=False, when="selectBoxes", eq="a"),
        )
        data = FormioData({"selectBoxes": {"a": False, "b": False}})
        config = FormioConfig(
            name="<test>", components=to_python([self.SELECTBOXES, component])
        )

        result = is_hidden(component, data, config)

        self.assertFalse(result)

    def test_hidden_component_without_value_in_formio_data(self):
        # See #6275 and f600862dc82d770dfae8e6ceb2da088dba43e18d
        selectboxes = Selectboxes(
            key="selectBoxes",
            label="Select boxes",
            values=[Option(value="a", label="A"), Option(value="b", label="B")],
            hidden=True,
            clear_on_hide=True,
        )
        component = TextField(
            key="textfield",
            label="Text",
            conditional=Conditional(show=False, when="selectBoxes", eq="a"),
        )
        data = FormioData()
        assert "selectBoxes" not in data
        config = FormioConfig(
            name="<test>", components=to_python([selectboxes, component])
        )

        result = is_hidden(component, data, config)

        self.assertFalse(result)


class FileReferenceVisibilityTests(TestCase):
    FILE = File(key="file", label="File", file=FileOptions(type=[]))

    def test_is_hidden_in_frontend_with_file(self):
        # issue #6181 regression test
        component = TextField(
            key="textfield",
            label="Text",
            conditional=Conditional(
                show=False,
                when="file",
                # should be [], but formio-builder/formio legacy use(d) strings
                # FIXME: data migration + import convertor + update builder/renderer
                # logic
                eq="",
            ),
        )
        data = FormioData({"file": []})
        config = FormioConfig(
            name="<test>", components=to_python([self.FILE, component])
        )

        result = is_hidden(component, data, config)

        self.assertTrue(result)
