from collections.abc import Iterable, Iterator, Sequence
from copy import deepcopy
from unittest import TestCase

from hypothesis import assume, example, given, note, strategies as st

from .. import to_python
from ..base_component import Component, Conditional
from ..components import AnyComponent, Column, Columns, EditGrid, Fieldset, TextField
from ..datastructures import FormioConfig, FormioData
from ..tree import InvalidFormioTree
from ..typing import ComponentDict
from .search_strategies import (
    any_component,
    columns_component,
    component_lists,
    fieldset_component,
    formio_key,
)

# simple component types that don't need additional required properties beyond the usual
simple_component_type = st.sampled_from(
    [
        "bsn",
        "checkbox",
        "email",
        "licenseplate",
        "number",
        "phoneNumber",
        "textfield",
    ]
)


class FormioConfigTests(TestCase):
    @given(
        duplicated_key=formio_key(),
        component_type_1=simple_component_type,
        component_type_2=simple_component_type,
    )
    def test_tree_building_enforces_unique_components(
        self, duplicated_key: str, component_type_1: str, component_type_2: str
    ):
        formio_config = FormioConfig(
            name="duplicates",
            components=[
                {
                    "type": component_type_1,
                    "key": duplicated_key,
                    "label": "Component 1",
                },
                {
                    "type": "fieldset",
                    "key": "nesting",
                    "label": "Fieldset for nesting",
                    "components": [
                        {
                            "type": component_type_2,
                            "key": duplicated_key,
                            "label": "Component 2",
                        },
                    ],
                },
            ],
        )

        assert formio_config.components  # sanity check msgspec conversion is ok

        with self.assertRaises(InvalidFormioTree):
            formio_config.tree

    def test_can_deepcopy_formio_config_with_cached_tree(self):
        formio_config = FormioConfig(
            name="copy_test",
            components=[
                {
                    "type": "textfield",
                    "key": "dummy",
                    "label": "Component 1",
                }
            ],
        )

        assert formio_config.components  # check that msgspec conversion is ok
        assert formio_config.tree  # check that tree can be built

        copy = deepcopy(formio_config)

        self.assertIsNot(copy, formio_config)
        textfield = copy["dummy"]
        assert isinstance(textfield, TextField)
        textfield.label = "Modified"

        original = formio_config["dummy"]
        assert isinstance(original, TextField)
        # not mutated because of deep copy
        self.assertEqual(original.label, "Component 1")

    @given(key=formio_key())
    def test_component_lookups_by_key(self, key: str):
        formio_config = FormioConfig(
            "lookups",
            components=[
                {
                    "type": "textfield",
                    "key": key,
                    "label": "Irrelevant",
                }
            ],
        )

        self.assertIsInstance(formio_config[key], TextField)

    @given(key=formio_key(), search_key=formio_key())
    def test_component_lookup_by_key_raises_keyerror_for_keys_that_dont_exist(
        self,
        key: str,
        search_key: str,
    ):
        assume(search_key != key)
        formio_config = FormioConfig(
            "lookups",
            components=[
                {
                    "type": "textfield",
                    "key": key,
                    "label": "Irrelevant",
                }
            ],
        )

        with self.assertRaises(KeyError):
            formio_config[search_key]

    def test_editgrid_lookups_by_key(self):
        outer_textfield: ComponentDict = {
            "type": "textfield",
            "key": "outerTextfield",
            "label": "outer text field",
        }
        inner_textfield: ComponentDict = {
            "type": "textfield",
            "key": "innerTextfield",
            "label": "inner text field",
        }
        editgrid: ComponentDict = {
            "type": "editgrid",
            "key": "editgrid",
            "label": "Repeating group",
            "groupLabel": "Item",
            "components": [inner_textfield],
        }

        formio_config = FormioConfig(
            name="test", components=[outer_textfield, editgrid]
        )

        with self.subTest("top level lookups"):
            top_level_editgrid = formio_config["editgrid"]

            self.assertIsInstance(top_level_editgrid, EditGrid)
            self.assertEqual(top_level_editgrid.key, "editgrid")

            self.assertIn("outerTextfield", formio_config)
            self.assertNotIn("innerTextfield", formio_config)

        with self.subTest("nested editgrid lookup"):
            self.assertIn("editgrid.innerTextfield", formio_config)

            nested_textfield = formio_config["editgrid.innerTextfield"]
            self.assertIsInstance(nested_textfield, TextField)

    def test_editgrid_with_layout_components_inside_used_namespaced_key_lookup(self):
        inner_textfield: ComponentDict = {
            "type": "textfield",
            "key": "innerTextfield",
            "label": "inner text field",
        }
        fieldset: ComponentDict = {
            "type": "fieldset",
            "key": "fieldset",
            "label": "Fieldset",
            "components": [inner_textfield],
        }
        editgrid: ComponentDict = {
            "type": "editgrid",
            "key": "editgrid",
            "label": "Repeating group",
            "groupLabel": "Item",
            "components": [fieldset],
        }
        formio_config = FormioConfig(name="test", components=[editgrid])

        nested_fieldset = formio_config["editgrid.fieldset"]
        self.assertIsInstance(nested_fieldset, Fieldset)
        nested_textfield = formio_config["editgrid.innerTextfield"]
        self.assertIsInstance(nested_textfield, TextField)

    def test_nested_editgrids(self):
        inner_textfield: ComponentDict = {
            "type": "textfield",
            "key": "innerTextfield",
            "label": "inner text field",
        }
        inner_editgrid: ComponentDict = {
            "type": "editgrid",
            "key": "child",
            "label": "Repeating group",
            "groupLabel": "Item",
            "components": [inner_textfield],
        }
        outer_textfield: ComponentDict = {
            "type": "textfield",
            "key": "outerTextfield",
            "label": "outer text field",
        }
        outer_editgrid: ComponentDict = {
            "type": "editgrid",
            "key": "parent",
            "label": "Repeating group",
            "groupLabel": "Item",
            "components": [outer_textfield, inner_editgrid],
        }

        formio_config = FormioConfig(name="test", components=[outer_editgrid])

        editgrid = formio_config["parent"]
        self.assertIsInstance(editgrid, EditGrid)
        text_in_parent_editgrid = formio_config["parent.outerTextfield"]
        self.assertIsInstance(text_in_parent_editgrid, TextField)
        child_editgrid = formio_config["parent.child"]
        self.assertIsInstance(child_editgrid, EditGrid)
        self.assertEqual(child_editgrid.key, "child")
        text_in_child_editgrid = formio_config["parent.child.innerTextfield"]
        self.assertIsInstance(text_in_child_editgrid, TextField)
        self.assertEqual(text_in_child_editgrid.key, "innerTextfield")

    @given(components=component_lists())
    def test_iterating_over_config_yields_component_instances(
        self, components: Sequence[AnyComponent]
    ):
        component_dicts = to_python(components)
        formio_config = FormioConfig("iter", components=component_dicts)

        for component in formio_config:
            self.assertIsInstance(component, Component)

    def test_lookup_parents_for_given_component(self):
        leaf = TextField(key="leaf", label="Leaf")
        inner = Fieldset(key="inner", label="Inner", components=[leaf])
        outer = Fieldset(key="outer", label="Outer", components=[inner])
        formio_config = FormioConfig("parents", components=to_python([outer]))

        self.assertEqual(formio_config.get_parents("leaf"), [outer, inner])
        self.assertEqual(formio_config.get_parents("inner"), [outer])
        self.assertEqual(formio_config.get_parents("outer"), [])

    @given(components=component_lists(min_size=1))
    def test_get_parents_matches_tree_path(self, components: Sequence[AnyComponent]):

        # build up the expected ancestors for each component, recursing into the known
        # collection component types
        def _walk(
            _components: Sequence[AnyComponent], _ancestors: Iterable[AnyComponent] = ()
        ) -> Iterator[tuple[AnyComponent, Sequence[AnyComponent]]]:
            for component in _components:
                yield component, list(_ancestors)
                match component:
                    case Fieldset():
                        yield from _walk(component.components, (*_ancestors, component))
                    case Columns():
                        for column in component.columns:
                            yield from _walk(
                                column.components, (*_ancestors, component)
                            )
                    case EditGrid():
                        yield from _walk(component.components, (*_ancestors, component))
                    case _:
                        pass

        formio_config = FormioConfig("parents", components=to_python(components))

        for component, expected_parents in _walk(components):
            note(f"Checking parents of {component.key}")
            self.assertEqual(
                formio_config.get_parents(component.key, ignore_editgrid_prefix=True),
                expected_parents,
                msg=f"wrong parents for {component.key}",
            )

    def test_lookup_parents_for_editgrid_component_by_namespaced_path(self):
        inner_textfield = TextField(key="innerTextfield", label="inner text field")
        editgrid = EditGrid(
            key="editgrid",
            label="Repeating group",
            group_label="Item",
            components=[inner_textfield],
        )
        formio_config = FormioConfig(name="test", components=to_python([editgrid]))

        parents = formio_config.get_parents("editgrid.innerTextfield")

        self.assertEqual(parents, [editgrid])

    def test_lookup_parents_with_nonexistent_key_raises_valueerror(self):
        textfield = TextField(key="text", label="Text")
        formio_config = FormioConfig(name="test", components=to_python([textfield]))

        with self.assertRaisesRegex(
            ValueError,
            "Invalid component key 'iDoNotExist' specified - it does not exist.",
        ):
            formio_config.get_parents("iDoNotExist")

    @given(components=component_lists(min_size=1))
    def test_get_children_matches_tree_path(self, components: Sequence[AnyComponent]):

        def _direct_children(component: AnyComponent) -> Sequence[AnyComponent]:
            match component:
                case Fieldset() | EditGrid():
                    return component.components
                case Columns():
                    return [
                        child
                        for column in component.columns
                        for child in column.components
                    ]
                case _:  # leaf node, has no children
                    return []

        def _expected_children(component: AnyComponent) -> list[AnyComponent]:
            # All descendants, depth-first in document order. A nested editgrid is
            # itself a descendant, but its children are not (it's treated as a leaf).
            children: list[AnyComponent] = []
            for child in _direct_children(component):
                children.append(child)
                if not isinstance(child, EditGrid):
                    children.extend(_expected_children(child))
            return children

        def _walk(
            _components: Sequence[AnyComponent], namespace: str = ""
        ) -> Iterator[tuple[str, Sequence[AnyComponent]]]:
            # Yield every component in the tree with its lookup key - components
            # inside editgrids are only addressable through the namespaced key.
            for component in _components:
                lookup_key = (
                    f"{namespace}.{component.key}" if namespace else component.key
                )
                yield lookup_key, _expected_children(component)
                child_namespace = (
                    lookup_key if isinstance(component, EditGrid) else namespace
                )
                yield from _walk(_direct_children(component), child_namespace)

        formio_config = FormioConfig("children", components=to_python(components))

        for lookup_key, expected_children in _walk(components):
            note(f"Checking children of {lookup_key}")
            self.assertEqual(
                list(formio_config.get_children(lookup_key)),
                list(expected_children),
                msg=f"wrong children for {lookup_key}",
            )

    def test_lookup_children_with_nonexistent_key_raises_valueerror(self):
        textfield = TextField(key="text", label="Text")
        formio_config = FormioConfig(name="test", components=to_python([textfield]))

        with self.assertRaisesRegex(
            ValueError,
            "Invalid component key 'iDoNotExist' specified - it does not exist.",
        ):
            formio_config.get_children("iDoNotExist")

    def test_formio_config_supports_replacing_components(self):
        replacement = TextField(key="replacement", label="Replacement")
        unrelated = TextField(key="unrelated", label="unrelated")
        formio_config = FormioConfig(
            "tests", components=to_python([TextField(key="original", label="Original")])
        )
        original = formio_config["original"]

        with (
            self.subTest("raises for components not in the tree"),
            self.assertRaises(KeyError),
        ):
            formio_config.replace_component_with(
                original=unrelated, replacement=replacement
            )

        with self.subTest("replace component in tree"):
            formio_config.replace_component_with(
                original=original, replacement=replacement
            )

            self.assertEqual(list(formio_config), [replacement])
            self.assertNotIn("original", formio_config)
            self.assertIn("replacement", formio_config)

    def test_formio_config_does_not_support_replacing_editgrid_children(self):
        edit_grid = EditGrid(
            key="editgrid",
            label="Edit grid",
            group_label="Item",
            components=[TextField(key="leaf", label="Leaf")],
        )
        replacement = TextField(key="replacement", label="Replacement")
        formio_config = FormioConfig("tests", components=to_python([edit_grid]))
        original = formio_config["editgrid.leaf"]

        with self.assertRaises(KeyError):
            formio_config.replace_component_with(
                original=original, replacement=replacement
            )

    @given(
        layout_component=st.one_of(
            fieldset_component(max_depth=0), columns_component(max_depth=0)
        ),
        replacement=any_component(),
    )
    @example(
        layout_component=Fieldset(
            key="0", label="", components=[]
        ),  # considered a leaf node
        replacement=TextField(key="0", label=""),
    )
    def test_cannot_replace_layout_components(
        self,
        layout_component: AnyComponent,
        replacement: AnyComponent,
    ):
        formio_config = FormioConfig("tests", components=to_python([layout_component]))
        with self.assertRaises(TypeError):
            formio_config.replace_component_with(
                original=layout_component,
                replacement=replacement,
            )

    @given(
        leaf_component=any_component(max_depth=0),
        replacement=st.one_of(
            fieldset_component(max_depth=0), columns_component(max_depth=0)
        ),
    )
    def test_cannot_replace_leaf_component_with_layout_component(
        self,
        leaf_component: AnyComponent,
        replacement: AnyComponent,
    ):
        formio_config = FormioConfig("tests", components=to_python([leaf_component]))
        with self.assertRaises(TypeError):
            formio_config.replace_component_with(
                original=leaf_component,
                replacement=replacement,
            )

    def test_can_replace_components_inside_layout_components(self):
        original1 = TextField(key="original1", label="Original 1")
        original2 = TextField(key="original2", label="Original 1")
        fieldset = Fieldset(key="fieldset", label="Fieldset", components=[original1])
        columns = Columns(
            key="columns",
            columns=[
                Column(size=6, size_mobile=4, components=[]),
                Column(size=6, size_mobile=4, components=[original2]),
            ],
        )
        replacement1 = TextField(key="replacement1", label="Replacement 1")
        replacement2 = TextField(key="replacement2", label="Replacement 2")

        formio_config = FormioConfig("tests", components=to_python([fieldset, columns]))

        with self.subTest("replace inside fieldset"):
            formio_config.replace_component_with(
                original=formio_config["original1"],
                replacement=replacement1,
            )

            self.assertNotIn("original1", formio_config)
            fieldset = formio_config.components[0]
            assert isinstance(fieldset, Fieldset)
            self.assertEqual(fieldset.components[0], replacement1)

        with self.subTest("replace inside columns"):
            formio_config.replace_component_with(
                original=formio_config["original2"],
                replacement=replacement2,
            )

            self.assertNotIn("original2", formio_config)
            columns = formio_config.components[1]
            assert isinstance(columns, Columns)
            self.assertEqual(columns.columns[1].components[0], replacement2)

    def test_visibility_check_takes_parents_into_account(self):
        hidden_fieldset = Fieldset(
            key="hiddenFieldset",
            hidden=True,
            label="Hidden fieldset",
            components=[TextField(key="textfield", label="Not hidden", hidden=False)],
        )
        formio_config = FormioConfig("tests", components=to_python([hidden_fieldset]))

        textfield_hidden = formio_config.is_hidden("textfield", values=FormioData())

        self.assertTrue(textfield_hidden)

    def test_visibility_check_takes_conditionals_into_account(self):
        reference = TextField(key="reference", label="Reference")
        component = TextField(
            key="textfield",
            label="Text field",
            hidden=True,
            conditional=Conditional(show=True, when="reference", eq="show textfield"),
        )
        formio_config = FormioConfig(
            "tests", components=to_python([reference, component])
        )
        data = FormioData({"reference": "show textfield"})

        textfield_hidden = formio_config.is_hidden("textfield", values=data)

        self.assertFalse(textfield_hidden)
