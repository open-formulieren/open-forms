from django.test import SimpleTestCase

from unittest_parametrize import ParametrizedTestCase, parametrize

from ..migration_converters import (
    empty_errors_property,
    ensure_addressnl_has_deriveAddress,
    ensure_licensplate_validate_pattern,
    ensure_map_has_interactions,
    ensure_postcode_validate_pattern,
    fix_empty_date_datetime_or_time_default_value,
    fix_empty_default_value,
    fix_file_default_value,
    fix_multiple_empty_default_value,
    move_renamed_formio_properties,
    normalize_date_default_value,
    normalize_time_default_value,
    remove_default_value_translation,
    remove_empty_conditional_values,
    remove_empty_min_max_validation_spec,
    remove_unused_error_keys,
    replace_empty_datepicker_properties,
    set_openforms_datasrc,
)
from ..typing import (
    AddressNLComponent,
    Component,
    DateComponent,
    DatetimeComponent,
    FileComponent,
    MapComponent,
)


class LicensePlateTests(SimpleTestCase):
    def test_noop(self):
        component: Component = {
            "type": "licenseplate",
            "key": "licensePlate",
            "label": "Licenseplate",
            "validate": {
                "pattern": r"^[a-zA-Z0-9]{1,3}\-[a-zA-Z0-9]{1,3}\-[a-zA-Z0-9]{1,3}$"  # type: ignore
            },
        }

        changed = ensure_licensplate_validate_pattern(component)

        self.assertFalse(changed)

    def test_multiple_noop(self):
        component: Component = {
            "type": "licenseplate",
            "key": "licensePlate",
            "label": "Licenseplate",
            "multiple": True,
            "defaultValue": [],
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_default_value_noop(self):
        component: Component = {
            "type": "licenseplate",
            "key": "licensePlate",
            "label": "Licenseplate",
            "defaultValue": "",
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_default_value_none_changed(self):
        component: Component = {
            "type": "licenseplate",
            "key": "licensePlate",
            "label": "Licenseplate",
            "defaultValue": None,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], "")

    def test_no_default_value_doesnt_change(self):
        component: Component = {
            "type": "licenseplate",
            "key": "licensePlate",
            "label": "Licenseplate",
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_multiple_default_value_none_changed(self):
        component: Component = {
            "type": "licenseplate",
            "key": "licensePlate",
            "label": "Licenseplate",
            "defaultValue": [None],
            "multiple": True,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [""])

    def test_multiple_default_value_string_changed(self):
        component: Component = {
            "type": "licenseplate",
            "key": "licensePlate",
            "label": "Licenseplate",
            "multiple": True,
            "defaultValue": "",
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_multiple_default_value_with_none_changed(self):
        component: Component = {
            "type": "licenseplate",
            "key": "licensePlate",
            "label": "Licenseplate",
            "defaultValue": ["foo", None, "bar"],
            "multiple": True,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], ["foo", "", "bar"])

    def test_empty_conditional_value(self):
        empty_eq_component: Component = {
            "type": "licenseplate",
            "key": "licensePlate",
            "label": "Licenseplate",
            "validate": {
                "pattern": r"^[a-zA-Z0-9]{1,3}\-[a-zA-Z0-9]{1,3}\-[a-zA-Z0-9]{1,3}$"  # type: ignore
            },
            "conditional": {
                "eq": "",
                "show": True,
                "when": "textfield",
            },
        }

        changed = remove_empty_conditional_values(empty_eq_component)

        with self.subTest(component=empty_eq_component):
            self.assertFalse(changed)
            self.assertEqual(
                empty_eq_component["conditional"],
                {"show": True, "when": "textfield", "eq": ""},
            )

        empty_eq_show_component: Component = {
            "type": "licenseplate",
            "key": "licensePlate",
            "label": "Licenseplate",
            "validate": {
                "pattern": r"^[a-zA-Z0-9]{1,3}\-[a-zA-Z0-9]{1,3}\-[a-zA-Z0-9]{1,3}$"  # type: ignore
            },
            "conditional": {
                "eq": "",
                "show": False,
                "when": "textfield",
            },
        }

        changed = remove_empty_conditional_values(empty_eq_show_component)

        with self.subTest(component=empty_eq_show_component):
            self.assertFalse(changed)
            self.assertEqual(
                empty_eq_show_component["conditional"],
                {"show": False, "when": "textfield", "eq": ""},
            )

        empty_show_component: Component = {
            "type": "licenseplate",
            "key": "licensePlate",
            "label": "Licenseplate",
            "conditional": {
                "eq": 0,
                "show": "",
                "when": "number",
            },
        }

        changed = remove_empty_conditional_values(empty_show_component)

        with self.subTest(component=empty_show_component):
            self.assertTrue(changed)
            self.assertEqual(
                empty_show_component["conditional"],
                {"when": "number", "eq": 0},
            )

        empty_when_component: Component = {
            "type": "licenseplate",
            "key": "licensePlate",
            "label": "Licenseplate",
            "conditional": {
                "eq": 0,
                "show": True,
                "when": "",
            },
        }

        changed = remove_empty_conditional_values(empty_when_component)

        with self.subTest(component=empty_when_component):
            self.assertTrue(changed)
            self.assertEqual(
                empty_when_component["conditional"],
                {"eq": 0, "show": True},
            )

    def test_non_empty_errors(self):
        component: Component = {
            "type": "licenseplate",
            "key": "licensePlate",
            "label": "Licenseplate",
            "validate": {
                "pattern": r"^[a-zA-Z0-9]{1,3}\-[a-zA-Z0-9]{1,3}\-[a-zA-Z0-9]{1,3}$"  # type: ignore
            },
            "errors": {"foo": "bar"},
        }

        with self.subTest(component=component):
            changed = empty_errors_property(component)

            self.assertTrue(changed)
            self.assertEqual(component["errors"], {})

        component: Component = {
            "type": "licenseplate",
            "key": "licensePlate",
            "label": "Licenseplate",
            "validate": {
                "pattern": r"^[a-zA-Z0-9]{1,3}\-[a-zA-Z0-9]{1,3}\-[a-zA-Z0-9]{1,3}$"  # type: ignore
            },
            "errors": None,
        }

        with self.subTest(component=component):
            changed = empty_errors_property(component)

            self.assertTrue(changed)
            self.assertEqual(component["errors"], {})

    def test_empty_errors(self):
        component: Component = {
            "type": "licenseplate",
            "key": "licensePlate",
            "label": "Licenseplate",
            "validate": {
                "pattern": r"^[a-zA-Z0-9]{1,3}\-[a-zA-Z0-9]{1,3}\-[a-zA-Z0-9]{1,3}$"  # type: ignore
            },
            "errors": {},
        }

        changed = empty_errors_property(component)

        self.assertFalse(changed)
        self.assertEqual(component["errors"], {})


class PostCodeTests(SimpleTestCase):
    def test_noop(self):
        component: Component = {
            "type": "postcode",
            "key": "postcode",
            "validate": {
                "pattern": r"^[1-9][0-9]{3} ?(?!sa|sd|ss|SA|SD|SS)[a-zA-Z]{2}$"  # type: ignore
            },
        }

        changed = ensure_postcode_validate_pattern(component)

        self.assertFalse(changed)

    def test_null_default_value(self):
        component: Component = {
            "type": "postcode",
            "key": "postcode",
            "label": "postcode",
            "validate": {
                "pattern": r"^[1-9][0-9]{3} ?(?!sa|sd|ss|SA|SD|SS)[a-zA-Z]{2}$"  # type: ignore
            },
            "defaultValue": None,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], "")

    def test_null_default_value_multiple(self):
        component: Component = {
            "type": "postcode",
            "key": "postcode",
            "label": "postcode",
            "validate": {
                "pattern": r"^[1-9][0-9]{3} ?(?!sa|sd|ss|SA|SD|SS)[a-zA-Z]{2}$"  # type: ignore
            },
            "multiple": True,
            "defaultValue": None,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_multiple_default_value_string_changed(self):
        component: Component = {
            "type": "postcode",
            "key": "postcode",
            "label": "postcode",
            "multiple": True,
            "defaultValue": "",
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_non_empty_errors(self):
        component: Component = {
            "type": "postcode",
            "key": "postcode",
            "validate": {
                "pattern": r"^[1-9][0-9]{3} ?(?!sa|sd|ss|SA|SD|SS)[a-zA-Z]{2}$"  # type: ignore
            },
            "errors": {"foo": "bar"},
        }

        with self.subTest(component=component):
            changed = empty_errors_property(component)

            self.assertTrue(changed)
            self.assertEqual(component["errors"], {})

        component: Component = {
            "type": "postcode",
            "key": "postcode",
            "validate": {
                "pattern": r"^[1-9][0-9]{3} ?(?!sa|sd|ss|SA|SD|SS)[a-zA-Z]{2}$"  # type: ignore
            },
            "errors": None,
        }

        with self.subTest(component=component):
            changed = empty_errors_property(component)

            self.assertTrue(changed)
            self.assertEqual(component["errors"], {})

    def test_empty_errors(self):
        component: Component = {
            "type": "postcode",
            "key": "postcode",
            "validate": {
                "pattern": r"^[1-9][0-9]{3} ?(?!sa|sd|ss|SA|SD|SS)[a-zA-Z]{2}$"  # type: ignore
            },
            "errors": {},
        }

        changed = empty_errors_property(component)

        self.assertFalse(changed)
        self.assertEqual(component["errors"], {})


class DatetimeTests(ParametrizedTestCase, SimpleTestCase):
    def test_empty_min_date_property(self):
        component: Component = {
            "type": "datetime",
            "key": "datetime",
            "datePicker": {"minDate": ""},
        }

        changed = replace_empty_datepicker_properties(component)

        self.assertTrue(changed)
        self.assertEqual(component["datePicker"]["minDate"], None)

    def test_empty_max_date_property(self):
        component: Component = {
            "type": "datetime",
            "key": "datetime",
            "datePicker": {"maxDate": ""},
        }

        changed = replace_empty_datepicker_properties(component)

        self.assertTrue(changed)
        self.assertEqual(component["datePicker"]["maxDate"], None)

    @parametrize("prop", ("minDate", "maxDate"))
    def test_fix_missing_mode_in_validation_configuration(self, prop):
        with self.subTest("remove invalid config"):
            component: DatetimeComponent = {
                "type": "date",
                "key": "aDate",
                "label": "Date",
                "openForms": {prop: {}},
            }

            changed = remove_empty_min_max_validation_spec(component)

            self.assertTrue(changed)
            self.assertNotIn(prop, component["openForms"])

        with self.subTest("keep valid config"):
            component: DatetimeComponent = {
                "type": "date",
                "key": "aDate",
                "label": "Date",
                "openForms": {prop: {"mode": ""}},
            }

            changed = remove_empty_min_max_validation_spec(component)

            self.assertFalse(changed)
            self.assertIn(prop, component["openForms"])
            self.assertIn("mode", component["openForms"][prop])

    def test_multiple_noop(self):
        component: Component = {
            "type": "datetime",
            "key": "datetime",
            "label": "Datetime",
            "multiple": True,
            "defaultValue": [],
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)
        self.assertFalse(changed)

    def test_default_value_noop(self):
        component: Component = {
            "type": "datetime",
            "key": "datetime",
            "label": "Datetime",
            "defaultValue": None,
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)
        self.assertFalse(changed)

    def test_default_value_empty_string_changed(self):
        component: Component = {
            "type": "datetime",
            "key": "datetime",
            "label": "Datetime",
            "defaultValue": "",
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)

        self.assertTrue(changed)
        self.assertIsNone(component["defaultValue"])

    def test_no_default_value_noop(self):
        component: Component = {
            "type": "datetime",
            "key": "datetime",
            "label": "Datetime",
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)
        self.assertFalse(changed)

    def test_multiple_default_value_empty_string_in_array_changed(self):
        component: Component = {
            "type": "datetime",
            "key": "datetime",
            "label": "Datetime",
            "defaultValue": [""],
            "multiple": True,
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [None])

    def test_multiple_default_value_with_empty_string_changed(self):
        component: Component = {
            "type": "datetime",
            "key": "datetime",
            "label": "Datetime",
            "defaultValue": [
                "2026-09-01T21:20:00+02:00",
                "",
                "2025-01-01T00:00:00Z",
            ],
            "multiple": True,
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(
            component["defaultValue"],
            [
                "2026-09-01T21:20:00+02:00",
                None,
                "2025-01-01T00:00:00Z",
            ],
        )

    def test_multiple_default_value_none_changed(self):
        component: Component = {
            "type": "datetime",
            "key": "datetime",
            "label": "Datetime",
            "multiple": True,
            "defaultValue": None,
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_multiple_default_value_string_changed(self):
        component: Component = {
            "type": "datetime",
            "key": "datetime",
            "label": "Datetime",
            "multiple": True,
            "defaultValue": "",
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])


class SelectTests(SimpleTestCase):
    def test_no_multiple_noop(self):
        component: Component = {
            "type": "select",
            "key": "select",
            "label": "Select",
            "data": {"values": []},
        }

        changed = fix_multiple_empty_default_value(component)

        self.assertFalse(changed)

    def test_default_value_noop(self):
        component: Component = {
            "type": "select",
            "key": "select",
            "label": "Select",
            "multiple": True,
            "defaultValue": [],
            "data": {"values": []},
        }

        changed = fix_multiple_empty_default_value(component)

        self.assertFalse(changed)

    def test_default_value_changed(self):
        component: Component = {
            "type": "select",
            "key": "select",
            "label": "Select",
            "multiple": True,
            "defaultValue": [""],
            "data": {"values": []},
        }

        changed = fix_multiple_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_null_default_value(self):
        component: Component = {
            "type": "select",
            "key": "select",
            "label": "Select",
            "defaultValue": None,
            "data": {"values": []},
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], "")

    def test_null_default_value_multiple(self):
        component: Component = {
            "type": "select",
            "key": "select",
            "label": "Select",
            "multiple": True,
            "defaultValue": None,
            "data": {"values": []},
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_unused_error_keys(self):
        component: Component = {
            "type": "select",
            "key": "select",
            "label": "Select",
            "translatedErrors": {
                "en": {
                    "pattern": "{{ field }} has the wrong pattern!!!",
                    "required": "{{ field }} is required!!!",
                    "maxLength": "{{ field }} is too long!!!",
                },
                "nl": {
                    "pattern": "{{ field }} komt niet overeen met de regex!!!",
                    "required": "{{ field }} is verplicht!!!",
                    "maxLength": "{{ field }} is te lang!!!",
                },
            },
            "data": {"values": []},
        }

        changed = remove_unused_error_keys(component)

        self.assertTrue(changed)
        self.assertEqual(
            component["translatedErrors"],
            {
                "en": {
                    "required": "{{ field }} is required!!!",
                },
                "nl": {
                    "required": "{{ field }} is verplicht!!!",
                },
            },
        )

    def test_used_error_keys(self):
        component: Component = {
            "type": "select",
            "key": "select",
            "label": "Select",
            "translatedErrors": {
                "en": {
                    "required": "{{ field }} is required!!!",
                },
                "nl": {
                    "required": "{{ field }} is verplicht!!!",
                },
            },
            "data": {"values": []},
        }

        changed = remove_unused_error_keys(component)

        self.assertFalse(changed)

    def test_add_missing_data_src(self):
        with self.subTest("no datasrc"):
            component: Component = {
                "type": "select",
                "key": "select",
                "label": "Select",
                "data": {"values": []},
            }

            changed = set_openforms_datasrc(component)

            self.assertTrue(changed)
            assert "openForms" in component
            assert "dataSrc" in component["openForms"]
            self.assertEqual(component["openForms"]["dataSrc"], "manual")

        with self.subTest("datasrc already set"):
            component: Component = {
                "type": "select",
                "key": "select",
                "label": "Select",
                "data": {"values": []},
                "openForms": {"dataSrc": "manual"},
            }

            changed = set_openforms_datasrc(component)

            self.assertFalse(changed)


class TextTests(SimpleTestCase):
    def test_multiple_noop(self):
        component: Component = {
            "type": "textfield",
            "key": "textField",
            "label": "Text field",
            "multiple": True,
            "defaultValue": [],
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_default_value_noop(self):
        component: Component = {
            "type": "textfield",
            "key": "textField",
            "label": "Text field",
            "defaultValue": "",
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_default_value_none_changed(self):
        component: Component = {
            "type": "textfield",
            "key": "textField",
            "label": "Text field",
            "defaultValue": None,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], "")

    def test_no_default_value_doesnt_change(self):
        component: Component = {
            "type": "textfield",
            "key": "textField",
            "label": "Text field",
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_multiple_default_value_none_in_array_changed(self):
        component: Component = {
            "type": "textfield",
            "key": "textField",
            "label": "Text field",
            "defaultValue": [None],
            "multiple": True,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [""])

    def test_multiple_default_value_with_none_changed(self):
        component: Component = {
            "type": "textfield",
            "key": "textField",
            "label": "Text field",
            "defaultValue": ["foo", None, "bar"],
            "multiple": True,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], ["foo", "", "bar"])

    def test_multiple_default_value_none_changed(self):
        component: Component = {
            "key": "textField",
            "label": "Text Field",
            "type": "textfield",
            "multiple": True,
            "defaultValue": None,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_multiple_default_value_string_changed(self):
        component: Component = {
            "key": "textField",
            "label": "Text Field",
            "type": "textfield",
            "multiple": True,
            "defaultValue": "",
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_non_empty_errors(self):
        component: Component = {
            "type": "textfield",
            "key": "textField",
            "label": "Text field",
            "errors": {"foo": "bar"},
        }

        with self.subTest(component=component):
            changed = empty_errors_property(component)

            self.assertTrue(changed)
            self.assertEqual(component["errors"], {})

        component: Component = {
            "type": "textfield",
            "key": "textField",
            "label": "Text field",
            "errors": None,
        }

        with self.subTest(component=component):
            changed = empty_errors_property(component)

            self.assertTrue(changed)
            self.assertEqual(component["errors"], {})

    def test_empty_errors(self):
        component: Component = {
            "type": "textfield",
            "key": "textField",
            "label": "Text field",
            "errors": {},
        }

        changed = empty_errors_property(component)

        self.assertFalse(changed)
        self.assertEqual(component["errors"], {})

    def test_default_value_translation(self):
        component: Component = {
            "type": "textfield",
            "key": "textField",
            "label": "Text field",
            "openForms": {
                "translations": {
                    "nl": {
                        "defaultValue": "Foobar",
                        "label": "Tekstveld",
                    },
                    "en": {
                        "defaultValue": "Foobar",
                        "label": "Text field",
                    },
                }
            },
        }

        changed = remove_default_value_translation(component)

        self.assertTrue(changed)
        self.assertEqual(
            component,
            {
                "type": "textfield",
                "key": "textField",
                "label": "Text field",
                "openForms": {
                    "translations": {
                        "nl": {
                            "label": "Tekstveld",
                        },
                        "en": {
                            "label": "Text field",
                        },
                    }
                },
            },
        )

    def test_translation(self):
        component: Component = {
            "type": "textfield",
            "key": "textField",
            "label": "Text field",
            "openForms": {
                "translations": {
                    "nl": {
                        "label": "Tekstveld",
                    },
                    "en": {
                        "label": "Text field",
                    },
                }
            },
        }

        changed = remove_default_value_translation(component)

        self.assertFalse(changed)


class EmailTests(SimpleTestCase):
    def test_multiple_noop(self):
        component: Component = {
            "type": "email",
            "key": "eMailadres",
            "label": "Emailadres",
            "multiple": True,
            "defaultValue": [],
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_default_value_noop(self):
        component: Component = {
            "type": "email",
            "key": "eMailadres",
            "label": "Emailadres",
            "defaultValue": "",
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_default_value_none_changed(self):
        component: Component = {
            "type": "email",
            "key": "eMailadres",
            "label": "Emailadres",
            "defaultValue": None,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], "")

    def test_no_default_value_doesnt_change(self):
        component: Component = {
            "type": "email",
            "key": "eMailadres",
            "label": "Emailadres",
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_multiple_default_value_none_changed(self):
        component: Component = {
            "type": "email",
            "key": "eMailadres",
            "label": "Emailadres",
            "defaultValue": [None],
            "multiple": True,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [""])

    def test_multiple_default_value_string_changed(self):
        component: Component = {
            "type": "email",
            "key": "eMailadres",
            "label": "Emailadres",
            "multiple": True,
            "defaultValue": "",
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_multiple_default_value_with_none_changed(self):
        component: Component = {
            "type": "email",
            "key": "eMailadres",
            "label": "Emailadres",
            "defaultValue": ["foo", None, "bar"],
            "multiple": True,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], ["foo", "", "bar"])

    def test_non_empty_errors(self):
        component: Component = {
            "type": "email",
            "key": "eMailadres",
            "label": "Emailadres",
            "errors": {"foo": "bar"},
        }

        with self.subTest(component=component):
            changed = empty_errors_property(component)

            self.assertTrue(changed)
            self.assertEqual(component["errors"], {})

        component: Component = {
            "type": "email",
            "key": "eMailadres",
            "label": "Emailadres",
            "errors": None,
        }

        with self.subTest(component=component):
            changed = empty_errors_property(component)

            self.assertTrue(changed)
            self.assertEqual(component["errors"], {})

    def test_empty_errors(self):
        component: Component = {
            "type": "email",
            "key": "eMailadres",
            "label": "Emailadres",
            "errors": {},
        }

        changed = empty_errors_property(component)

        self.assertFalse(changed)
        self.assertEqual(component["errors"], {})

    def test_unused_error_keys(self):
        component: Component = {
            "type": "email",
            "key": "eMailadres",
            "label": "Emailadres",
            "translatedErrors": {
                "en": {
                    "pattern": "{{ field }} has the wrong pattern!!!",
                    "required": "{{ field }} is required!!!",
                    "maxLength": "{{ field }} is too long!!!",
                },
                "nl": {
                    "pattern": "{{ field }} komt niet overeen met de regex!!!",
                    "required": "{{ field }} is verplicht!!!",
                    "maxLength": "{{ field }} is te lang!!!",
                },
            },
        }

        changed = remove_unused_error_keys(component)

        self.assertTrue(changed)
        self.assertEqual(
            component["translatedErrors"],
            {
                "en": {
                    "required": "{{ field }} is required!!!",
                },
                "nl": {
                    "required": "{{ field }} is verplicht!!!",
                },
            },
        )


class TimeTests(ParametrizedTestCase, SimpleTestCase):
    def test_multiple_noop(self):
        component: Component = {
            "type": "time",
            "key": "time",
            "label": "Time",
            "multiple": True,
            "defaultValue": [],
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)

        self.assertFalse(changed)

    def test_default_value_noop(self):
        component: Component = {
            "type": "time",
            "key": "time",
            "label": "Time",
            "defaultValue": None,
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)

        self.assertFalse(changed)

    def test_default_value_empty_string_changed(self):
        component: Component = {
            "type": "time",
            "key": "time",
            "label": "Time",
            "defaultValue": "",
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], None)

    def test_no_default_value_doesnt_change(self):
        component: Component = {
            "type": "time",
            "key": "time",
            "label": "Time",
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)

        self.assertFalse(changed)

    def test_multiple_default_value_empty_string_changed(self):
        component: Component = {
            "type": "time",
            "key": "time",
            "label": "Time",
            "defaultValue": [""],
            "multiple": True,
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [None])

    def test_multiple_default_value_string_changed(self):
        component: Component = {
            "type": "time",
            "key": "time",
            "label": "Time",
            "multiple": True,
            "defaultValue": "",
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_multiple_default_value_with_empty_string_changed(self):
        component: Component = {
            "type": "time",
            "key": "time",
            "label": "Time",
            "defaultValue": ["11:11", "", "22:22"],
            "multiple": True,
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], ["11:11", None, "22:22"])

    @parametrize(
        ("original", "expected_changed", "expected"),
        [
            ("12:00", True, "12:00:00"),
            ("12:00:00", False, "12:00:00"),
            (None, False, None),
            (["12:00"], True, ["12:00:00"]),
            (["12:00", "23:15:00"], True, ["12:00:00", "23:15:00"]),
            (["12:00", None], True, ["12:00:00", None]),
            (["12:00:00", "23:15:00"], False, ["12:00:00", "23:15:00"]),
        ],
    )
    def test_normalize_times_to_rfc3339(self, original, expected_changed, expected):
        component: Component = {
            "type": "time",
            "key": "time",
            "label": "Time",
            "defaultValue": original,
            "multiple": isinstance(original, list),
        }

        changed = normalize_time_default_value(component)

        self.assertEqual(changed, expected_changed)
        self.assertEqual(component["defaultValue"], expected)


class PhoneNumberTests(SimpleTestCase):
    def test_multiple_noop(self):
        component: Component = {
            "type": "phoneNumber",
            "key": "telefoonnummer",
            "label": "Telefoonnummer",
            "multiple": True,
            "defaultValue": [],
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_default_value_noop(self):
        component: Component = {
            "type": "phoneNumber",
            "key": "telefoonnummer",
            "label": "Telefoonnummer",
            "defaultValue": "",
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_default_value_none_changed(self):
        component: Component = {
            "type": "phoneNumber",
            "key": "telefoonnummer",
            "label": "Telefoonnummer",
            "defaultValue": None,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], "")

    def test_no_default_value_doesnt_change(self):
        component: Component = {
            "type": "phoneNumber",
            "key": "telefoonnummer",
            "label": "Telefoonnummer",
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_multiple_default_value_none_changed(self):
        component: Component = {
            "type": "phoneNumber",
            "key": "telefoonnummer",
            "label": "Telefoonnummer",
            "defaultValue": [None],
            "multiple": True,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [""])

    def test_multiple_default_value_string_changed(self):
        component: Component = {
            "type": "phoneNumber",
            "key": "telefoonnummer",
            "label": "Telefoonnummer",
            "multiple": True,
            "defaultValue": "",
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_multiple_default_value_with_none_changed(self):
        component: Component = {
            "type": "phoneNumber",
            "key": "telefoonnummer",
            "label": "Telefoonnummer",
            "defaultValue": ["0612345678", None, "0687654321"],
            "multiple": True,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], ["0612345678", "", "0687654321"])

    def test_non_empty_errors(self):
        component: Component = {
            "type": "phoneNumber",
            "key": "telefoonnummer",
            "label": "Telefoonnummer",
            "errors": {"foo": "bar"},
        }

        with self.subTest(component=component):
            changed = empty_errors_property(component)

            self.assertTrue(changed)
            self.assertEqual(component["errors"], {})

        component: Component = {
            "type": "phoneNumber",
            "key": "telefoonnummer",
            "label": "Telefoonnummer",
            "errors": None,
        }

        with self.subTest(component=component):
            changed = empty_errors_property(component)

            self.assertTrue(changed)
            self.assertEqual(component["errors"], {})

    def test_empty_errors(self):
        component: Component = {
            "type": "phoneNumber",
            "key": "telefoonnummer",
            "label": "Telefoonnummer",
            "errors": {},
        }

        changed = empty_errors_property(component)

        self.assertFalse(changed)
        self.assertEqual(component["errors"], {})


class TextareaTests(SimpleTestCase):
    def test_multiple_noop(self):
        component: Component = {
            "type": "textarea",
            "key": "textArea",
            "label": "Textarea",
            "multiple": True,
            "defaultValue": [],
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_default_value_noop(self):
        component: Component = {
            "type": "textarea",
            "key": "textArea",
            "label": "Textarea",
            "defaultValue": "",
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_default_value_none_changed(self):
        component: Component = {
            "type": "textarea",
            "key": "textArea",
            "label": "Textarea",
            "defaultValue": None,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], "")

    def test_no_default_value_doesnt_change(self):
        component: Component = {
            "type": "textarea",
            "key": "textArea",
            "label": "Textarea",
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_multiple_default_value_none_changed(self):
        component: Component = {
            "type": "textarea",
            "key": "textArea",
            "label": "Textarea",
            "defaultValue": [None],
            "multiple": True,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [""])

    def test_multiple_default_value_string_changed(self):
        component: Component = {
            "type": "textarea",
            "key": "textArea",
            "label": "Textarea",
            "multiple": True,
            "defaultValue": "",
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_multiple_default_value_with_none_changed(self):
        component: Component = {
            "type": "textarea",
            "key": "textArea",
            "label": "Textarea",
            "defaultValue": ["foo", None, "bar"],
            "multiple": True,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], ["foo", "", "bar"])


class IBANTests(SimpleTestCase):
    def test_multiple_noop(self):
        component: Component = {
            "type": "iban",
            "key": "iban",
            "label": "iban",
            "multiple": True,
            "defaultValue": [],
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_default_value_noop(self):
        component: Component = {
            "type": "iban",
            "key": "iban",
            "label": "iban",
            "defaultValue": "",
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_default_value_none_changed(self):
        component: Component = {
            "type": "iban",
            "key": "iban",
            "label": "iban",
            "defaultValue": None,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], "")

    def test_no_default_value_doesnt_change(self):
        component: Component = {
            "type": "iban",
            "key": "iban",
            "label": "iban",
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_multiple_default_value_none_changed(self):
        component: Component = {
            "type": "iban",
            "key": "iban",
            "label": "iban",
            "defaultValue": [None],
            "multiple": True,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [""])

    def test_multiple_default_value_string_changed(self):
        component: Component = {
            "type": "iban",
            "key": "iban",
            "label": "iban",
            "multiple": True,
            "defaultValue": "",
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_multiple_default_value_with_none_changed(self):
        component: Component = {
            "type": "iban",
            "key": "iban",
            "label": "iban",
            "defaultValue": ["foo", None, "bar"],
            "multiple": True,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], ["foo", "", "bar"])


class AddressNLTests(SimpleTestCase):
    def test_existing_derive_address(self):
        component: AddressNLComponent = {
            "key": "addressNl",
            "type": "addressNL",
            "label": "Required AddressNL",
            "deriveAddress": False,
        }

        changed = ensure_addressnl_has_deriveAddress(component)

        self.assertFalse(changed)

    def test_missing_derive_address(self):
        component: AddressNLComponent = {
            "key": "addressNl",
            "type": "addressNL",
            "label": "Required AddressNL",
        }

        changed = ensure_addressnl_has_deriveAddress(component)

        self.assertTrue(changed)
        self.assertFalse(component["deriveAddress"])


class MapTests(SimpleTestCase):
    def test_existing_interactions(self):
        component: MapComponent = {
            "key": "map",
            "type": "map",
            "label": "Map",
            "useConfigDefaultMapSettings": True,
            "interactions": {"marker": False, "polygon": True, "polyline": True},
        }

        changed = ensure_map_has_interactions(component)

        self.assertFalse(changed)

    def test_missing_interactions(self):
        component: MapComponent = {
            "key": "map",
            "type": "map",
            "label": "Map",
            "useConfigDefaultMapSettings": True,
        }

        changed = ensure_map_has_interactions(component)

        self.assertTrue(changed)
        self.assertEqual(
            component["interactions"],
            {"marker": True, "polygon": False, "polyline": False},
        )


class RadioTests(SimpleTestCase):
    def test_no_default_value_doesnt_change(self):
        component: Component = {
            "type": "radio",
            "key": "radio",
            "label": "Radio field",
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_none_as_default_value_does_change(self):
        component: Component = {
            "type": "radio",
            "key": "radio",
            "label": "Radio field",
            "defaultValue": None,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], "")

    def test_empty_string_as_default_value_doesnt_change(self):
        component: Component = {
            "type": "radio",
            "key": "radio",
            "label": "Radio field",
            "defaultValue": "",
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_unused_error_keys(self):
        component: Component = {
            "type": "radio",
            "key": "radio",
            "label": "Radio field",
            "translatedErrors": {
                "en": {
                    "pattern": "{{ field }} has the wrong pattern!!!",
                    "required": "{{ field }} is required!!!",
                    "maxLength": "{{ field }} is too long!!!",
                },
                "nl": {
                    "pattern": "{{ field }} komt niet overeen met de regex!!!",
                    "required": "{{ field }} is verplicht!!!",
                    "maxLength": "{{ field }} is te lang!!!",
                },
            },
        }

        changed = remove_unused_error_keys(component)

        self.assertTrue(changed)
        self.assertEqual(
            component["translatedErrors"],
            {
                "en": {
                    "required": "{{ field }} is required!!!",
                },
                "nl": {
                    "required": "{{ field }} is verplicht!!!",
                },
            },
        )

    def test_add_missing_data_src(self):
        with self.subTest("no datasrc"):
            component: Component = {
                "type": "radio",
                "key": "radio",
                "label": "Radio",
                "values": [],
            }

            changed = set_openforms_datasrc(component)

            self.assertTrue(changed)
            assert "openForms" in component
            assert "dataSrc" in component["openForms"]
            self.assertEqual(component["openForms"]["dataSrc"], "manual")

        with self.subTest("datasrc already set"):
            component: Component = {
                "type": "radio",
                "key": "radio",
                "label": "Radio",
                "values": [],
                "openForms": {"dataSrc": "manual"},
            }

            changed = set_openforms_datasrc(component)

            self.assertFalse(changed)


class FileTests(SimpleTestCase):
    def test_none_as_default_value_does_change(self):
        component: FileComponent = {
            "type": "file",
            "key": "file",
            "label": "File",
            "defaultValue": None,
            "file": {"type": []},
        }

        changed = fix_file_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_multiple_none_as_default_value_does_change(self):
        component: FileComponent = {
            "type": "file",
            "key": "file",
            "label": "File",
            "multiple": True,
            "defaultValue": None,
            "file": {"type": []},
        }

        changed = fix_file_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_empty_list_as_default_value_doesnt_change(self):
        component: FileComponent = {
            "type": "file",
            "key": "file",
            "label": "File",
            "defaultValue": [],
            "file": {"type": []},
        }

        changed = fix_file_default_value(component)

        self.assertFalse(changed)

    def test_multiple_empty_list_as_default_value_doesnt_change(self):
        component: FileComponent = {
            "type": "file",
            "key": "file",
            "label": "File",
            "multiple": True,
            "defaultValue": [],
            "file": {"type": []},
        }

        changed = fix_file_default_value(component)

        self.assertFalse(changed)

    def test_none_in_list_as_default_value_does_change(self):
        component: FileComponent = {
            "type": "file",
            "key": "file",
            "label": "File",
            "multiple": True,
            "defaultValue": [None],
            "file": {"type": []},
        }

        changed = fix_file_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_move_image_resizing_options(self):
        with self.subTest("modified"):
            component: FileComponent = {
                "key": "file",
                "type": "file",
                "label": "File",
                "file": {"type": [], "allowedTypesLabels": []},
                "url": "",
                "of": {
                    "image": {
                        "resize": {
                            "apply": True,
                            "width": 400,
                            "height": 300,
                        }
                    }
                },
                "validate": {"maxLength": 1},
            }

            changed = move_renamed_formio_properties(component)

            self.assertTrue(changed)
            self.assertEqual(
                component["openForms"]["image"],
                {
                    "resize": {
                        "apply": True,
                        "width": 400,
                        "height": 300,
                    }
                },
            )

        with self.subTest("not modified"):
            component: FileComponent = {
                "key": "file",
                "type": "file",
                "label": "File",
                "file": {"type": [], "allowedTypesLabels": []},
                "url": "",
                "of": {
                    "image": {
                        "resize": {
                            "apply": True,
                            "width": 400,
                            "height": 300,
                        }
                    }
                },
                "openForms": {"image": {"resize": {"apply": False}}},
                "validate": {"maxLength": 1},
            }

            changed = move_renamed_formio_properties(component)

            self.assertFalse(changed)

    def test_move_use_config_file_types(self):
        with self.subTest("modified"):
            component: FileComponent = {
                "key": "file",
                "type": "file",
                "label": "File",
                "file": {"type": [], "allowedTypesLabels": []},
                "url": "",
                "validate": {"maxLength": 1},
                "useConfigFiletypes": True,
            }

            changed = move_renamed_formio_properties(component)

            self.assertTrue(changed)
            self.assertTrue(component["openForms"]["useConfigFiletypes"])

        with self.subTest("not modified"):
            component: FileComponent = {
                "key": "file",
                "type": "file",
                "label": "File",
                "file": {"type": [], "allowedTypesLabels": []},
                "url": "",
                "useConfigFiletypes": True,
                "openForms": {"useConfigFiletypes": False},
                "validate": {"maxLength": 1},
            }

            changed = move_renamed_formio_properties(component)

            self.assertFalse(changed)

    def test_map_file_number_uploads_allowed(self):
        with self.subTest("only single file allowed 1"):
            component1: FileComponent = {
                "key": "file",
                "type": "file",
                "label": "File",
                "file": {"type": [], "allowedTypesLabels": []},
                "url": "",
                # missing multiple is implicitly treated as 'false'
            }

            changed = move_renamed_formio_properties(component1)

            self.assertTrue(changed)
            self.assertEqual(component1["validate"]["maxLength"], 1)

        with self.subTest("only single file allowed 2"):
            component2: FileComponent = {
                "key": "file",
                "type": "file",
                "label": "File",
                "file": {"type": [], "allowedTypesLabels": []},
                "url": "",
                "multiple": False,
            }

            changed = move_renamed_formio_properties(component2)

            self.assertTrue(changed)
            self.assertEqual(component2["validate"]["maxLength"], 1)

        with self.subTest("multiple allowed but no limit set"):
            component3: FileComponent = {
                "key": "file",
                "type": "file",
                "label": "File",
                "file": {"type": [], "allowedTypesLabels": []},
                "url": "",
                "multiple": True,
            }

            changed = move_renamed_formio_properties(component3)

            self.assertTrue(changed)
            self.assertIsNone(component3["validate"]["maxLength"])

        with self.subTest("multiple allowed with limit"):
            component3: FileComponent = {
                "key": "file",
                "type": "file",
                "label": "File",
                "file": {"type": [], "allowedTypesLabels": []},
                "url": "",
                "multiple": True,
                "maxNumberOfFiles": 3,
            }

            changed = move_renamed_formio_properties(component3)

            self.assertTrue(changed)
            self.assertEqual(component3["validate"]["maxLength"], 3)

        with self.subTest("validate.maxLength already set"):
            component4: FileComponent = {
                "key": "file",
                "type": "file",
                "label": "File",
                "file": {"type": [], "allowedTypesLabels": []},
                "url": "",
                "multiple": True,
                "maxNumberOfFiles": 3,
                "validate": {"maxLength": 2},
            }

            changed = move_renamed_formio_properties(component4)

            self.assertFalse(changed)


class CheckboxTests(SimpleTestCase):
    def test_no_default_value_doesnt_change(self):
        component: Component = {
            "type": "checkbox",
            "key": "checkbox",
            "label": "Checkbox",
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_none_as_default_value_does_change(self):
        component: Component = {
            "type": "checkbox",
            "key": "checkbox",
            "label": "Checkbox",
            "defaultValue": None,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], False)

    def test_boolean_as_default_value_doesnt_change(self):
        component: Component = {
            "type": "checkbox",
            "key": "checkbox",
            "label": "Checkbox",
            "defaultValue": False,
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_unused_error_keys(self):
        component: Component = {
            "type": "checkbox",
            "key": "checkbox",
            "label": "Checkbox",
            "translatedErrors": {
                "en": {
                    "pattern": "{{ field }} has the wrong pattern!!!",
                    "required": "{{ field }} is required!!!",
                    "maxLength": "{{ field }} is too long!!!",
                },
                "nl": {
                    "pattern": "{{ field }} komt niet overeen met de regex!!!",
                    "required": "{{ field }} is verplicht!!!",
                    "maxLength": "{{ field }} is te lang!!!",
                },
            },
        }

        changed = remove_unused_error_keys(component)

        self.assertTrue(changed)
        self.assertEqual(
            component["translatedErrors"],
            {
                "en": {
                    "required": "{{ field }} is required!!!",
                },
                "nl": {
                    "required": "{{ field }} is verplicht!!!",
                },
            },
        )


class SignatureTests(SimpleTestCase):
    def test_no_default_value_doesnt_change(self):
        component: Component = {
            "type": "signature",
            "key": "signature",
            "label": "Signature",
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_none_as_default_value_does_change(self):
        component: Component = {
            "type": "signature",
            "key": "signature",
            "label": "Signature",
            "defaultValue": None,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], "")

    def test_empty_string_as_default_value_doesnt_change(self):
        component: Component = {
            "type": "signature",
            "key": "signature",
            "label": "Signature",
            "defaultValue": "",
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)


class EditGridTests(SimpleTestCase):
    def test_no_default_value_doesnt_change(self):
        component: Component = {
            "type": "editgrid",
            "key": "editgrid",
            "label": "Edit grid",
            "groupLabel": "Item",
            "components": [],
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)

    def test_none_as_default_value_does_change(self):
        component: Component = {
            "type": "editgrid",
            "key": "editgrid",
            "label": "Edit grid",
            "defaultValue": None,
            "groupLabel": "Item",
            "components": [],
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_empty_list_as_default_value_doesnt_change(self):
        component: Component = {
            "type": "editgrid",
            "key": "editgrid",
            "label": "Edit grid",
            "defaultValue": [],
            "groupLabel": "Item",
            "components": [],
        }

        changed = fix_empty_default_value(component)

        self.assertFalse(changed)


class BSNTests(SimpleTestCase):
    def test_null_default_value(self):
        component: Component = {
            "type": "bsn",
            "key": "bsn",
            "label": "BSN",
            "defaultValue": None,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], "")

    def test_null_default_value_multiple(self):
        component: Component = {
            "type": "bsn",
            "key": "bsn",
            "label": "BSN",
            "multiple": True,
            "defaultValue": None,
        }

        changed = fix_empty_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])


class DateTests(ParametrizedTestCase, SimpleTestCase):
    def test_empty_min_date_property(self):
        component: Component = {
            "key": "date",
            "type": "date",
            "label": "Date",
            "datePicker": {"minDate": ""},
        }

        changed = replace_empty_datepicker_properties(component)

        self.assertTrue(changed)
        self.assertEqual(component["datePicker"]["minDate"], None)

    def test_empty_max_date_property(self):
        component: Component = {
            "key": "date",
            "type": "date",
            "label": "Date",
            "datePicker": {"maxDate": ""},
        }

        changed = replace_empty_datepicker_properties(component)

        self.assertTrue(changed)
        self.assertEqual(component["datePicker"]["maxDate"], None)

    @parametrize("prop", ("minDate", "maxDate"))
    def test_fix_missing_mode_in_validation_configuration(self, prop):
        with self.subTest("remove invalid config"):
            component: DateComponent = {
                "type": "date",
                "key": "aDate",
                "label": "Date",
                "openForms": {prop: {}},
            }

            changed = remove_empty_min_max_validation_spec(component)

            self.assertTrue(changed)
            self.assertNotIn(prop, component["openForms"])

        with self.subTest("keep valid config"):
            component: DateComponent = {
                "type": "date",
                "key": "aDate",
                "label": "Date",
                "openForms": {prop: {"mode": ""}},
            }

            changed = remove_empty_min_max_validation_spec(component)

            self.assertFalse(changed)
            self.assertIn(prop, component["openForms"])
            self.assertIn("mode", component["openForms"][prop])

    def test_multiple_noop(self):
        component: Component = {
            "key": "date",
            "type": "date",
            "label": "Date",
            "multiple": True,
            "defaultValue": [],
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)
        self.assertFalse(changed)

    def test_default_value_noop(self):
        component: Component = {
            "key": "date",
            "type": "date",
            "label": "Date",
            "defaultValue": None,
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)
        self.assertFalse(changed)

    def test_default_value_empty_string_changed(self):
        component: Component = {
            "key": "date",
            "type": "date",
            "label": "Date",
            "defaultValue": "",
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], None)

    def test_no_default_value_noop(self):
        component: Component = {
            "key": "date",
            "type": "date",
            "label": "Date",
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)
        self.assertFalse(changed)

    def test_multiple_default_value_empty_string_in_array_changed(self):
        component: Component = {
            "key": "date",
            "type": "date",
            "label": "Date",
            "defaultValue": [""],
            "multiple": True,
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [None])

    def test_multiple_default_value_with_empty_string_changed(self):
        component: Component = {
            "key": "date",
            "type": "date",
            "label": "Date",
            "defaultValue": [
                "2025-01-01",
                "",
                "2026-07-31",
            ],
            "multiple": True,
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(
            component["defaultValue"],
            [
                "2025-01-01",
                None,
                "2026-07-31",
            ],
        )

    def test_multiple_default_value_none_changed(self):
        component: Component = {
            "key": "date",
            "type": "date",
            "label": "Date",
            "multiple": True,
            "defaultValue": None,
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    def test_multiple_default_value_string_changed(self):
        component: Component = {
            "key": "date",
            "type": "date",
            "label": "Date",
            "multiple": True,
            "defaultValue": "",
        }

        changed = fix_empty_date_datetime_or_time_default_value(component)

        self.assertTrue(changed)
        self.assertEqual(component["defaultValue"], [])

    @parametrize(
        ("input", "output"),
        [
            (None, None),
            ("2026-01-01", "2026-01-01"),
            ("2026-01-01T23:59:59Z", "2026-01-02"),
            ("2025-08-01T22:00:00+02:00", "2025-08-01"),
            ("2025-08-01T22:00:00+01:00", "2025-08-01"),
            ("2025-08-01T22:00:00+00:00", "2025-08-02"),
            ("2025-08-01T22:00:00", "2025-08-01"),
            # gibberish that can't be parsed -> kept as is
            ("gibberish", "gibberish"),
        ],
    )
    def test_default_value_normalized(
        self,
        input: str | None,
        output: str | None,
    ):
        with self.subTest(multiple=False):
            component1: Component = {
                "key": "date",
                "type": "date",
                "label": "Date",
                "multiple": False,
                "defaultValue": input,
            }

            normalize_date_default_value(component1)

            self.assertEqual(component1["defaultValue"], output)

        with self.subTest(multiple=True):
            component2: Component = {
                "key": "date",
                "type": "date",
                "label": "Date",
                "multiple": True,
                "defaultValue": [input],
            }

            normalize_date_default_value(component2)

            self.assertEqual(component2["defaultValue"], [output])


class SelectBoxTests(SimpleTestCase):
    def test_non_empty_errors(self):
        component: Component = {
            "key": "person.pets",
            "type": "selectboxes",
            "label": "Pets",
            "values": [
                {"value": "cat", "label": "Cat"},
                {"value": "dog", "label": "Dog"},
                {"value": "bird", "label": "Bird"},
            ],
            "errors": {"foo": "bar"},
        }

        with self.subTest(component=component):
            changed = empty_errors_property(component)

            self.assertTrue(changed)
            self.assertEqual(component["errors"], {})

        component: Component = {
            "key": "person.pets",
            "type": "selectboxes",
            "label": "Pets",
            "values": [
                {"value": "cat", "label": "Cat"},
                {"value": "dog", "label": "Dog"},
                {"value": "bird", "label": "Bird"},
            ],
            "errors": None,
        }

        with self.subTest(component=component):
            changed = empty_errors_property(component)

            self.assertTrue(changed)
            self.assertEqual(component["errors"], {})

    def test_empty_errors(self):
        component: Component = {
            "type": "selectboxes",
            "key": "telefoonnummer",
            "label": "Telefoonnummer",
            "errors": {},
        }

        changed = empty_errors_property(component)

        self.assertFalse(changed)
        self.assertEqual(component["errors"], {})

    def test_add_missing_data_src(self):
        with self.subTest("no datasrc"):
            component: Component = {
                "type": "selectboxes",
                "key": "selectboxes",
                "label": "Selectboxes",
                "values": [],
            }

            changed = set_openforms_datasrc(component)

            self.assertTrue(changed)
            assert "openForms" in component
            assert "dataSrc" in component["openForms"]
            self.assertEqual(component["openForms"]["dataSrc"], "manual")

        with self.subTest("datasrc already set"):
            component: Component = {
                "type": "selectboxes",
                "key": "selectboxes",
                "label": "Selectboxes",
                "values": [],
                "openForms": {"dataSrc": "manual"},
            }

            changed = set_openforms_datasrc(component)

            self.assertFalse(changed)
