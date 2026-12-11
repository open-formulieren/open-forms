from unittest import TestCase

from ..components import Column, Columns, EditGrid, Fieldset, TextField
from ..tree import InvalidFormioTree, build_component_tree, get_duplicates


class TreeUtilsTests(TestCase):
    def test_build_tree_raises_by_default_for_duplicate_component_keys(self):
        component1 = TextField(key="duplicate", label="Duplicate 1")
        component2 = TextField(key="duplicate", label="Duplicate 2")

        with self.assertRaises(InvalidFormioTree):
            build_component_tree(name="tests", components=[component1, component2])

    def test_report_duplicates_reports_all_branches(self):
        component1 = TextField(key="duplicate", label="Duplicate 11")
        component2 = TextField(key="duplicate", label="Duplicate 12")
        component3 = TextField(key="duplicate2", label="Duplicate 21")
        component4 = TextField(key="duplicate2", label="Duplicate 22")
        fieldset = Fieldset(key="fieldset", label="Fieldset", components=[component2])
        editgrid = EditGrid(
            key="editgrid", label="EG", group_label="Item", components=[component4]
        )
        columns = Columns(
            key="columns", columns=[Column(size=12, components=[component3])]
        )

        duplicates = get_duplicates([component1, fieldset, columns, editgrid])

        with self.subTest(key="duplicate"):
            branches = list(duplicates["duplicate"])

            self.assertEqual(
                branches,
                [
                    [component1],
                    [fieldset, component2],
                ],
            )

        with self.subTest(key="duplicate2"):
            branches = list(duplicates["duplicate2"])

            self.assertEqual(
                branches,
                [
                    [columns, component3],
                    [editgrid, component4],
                ],
            )

    def test_additional_duplicates_not_reported(self):
        # duplicate detection stops processing a node once the first duplicate is
        # discovered - meaning it's not guaranteed to report *all* duplicates in one
        # pass
        component1 = TextField(key="duplicate", label="Duplicate 1")
        component2 = TextField(key="duplicate", label="Duplicate 2")
        fieldset = Fieldset(key="duplicate", label="Fieldset", components=[component2])

        duplicates = get_duplicates([component1, fieldset])

        branches = list(duplicates["duplicate"])
        self.assertEqual(branches, [[component1], [fieldset]])

    def test_more_than_one_duplicate_reports_all_branches(self):
        component1 = TextField(key="duplicate", label="Duplicate 1")
        component2 = TextField(key="duplicate", label="Duplicate 2")
        component3 = TextField(key="duplicate", label="Duplicate 3")

        duplicates = get_duplicates([component1, component2, component3])

        branches = list(duplicates["duplicate"])
        self.assertEqual(branches, [[component1], [component2], [component3]])
