import timeit
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, tag

from openforms.contrib.customer_interactions.tests.factories import (
    CustomerInteractionsAPIGroupConfigFactory,
)
from openforms.prefill.constants import IdentifierRoles
from openforms.prefill.contrib.customer_interactions.constants import (
    PLUGIN_IDENTIFIER as COMMUNICATION_PREFERENCES_PLUGIN_IDENTIFIER,
)
from openforms.variables.constants import FormVariableDataTypes, FormVariableSources
from openforms.variables.tests.factories import ServiceFetchConfigurationFactory

from ...models import FormDefinition, FormStep, FormVariable
from ..factories import (
    FormDefinitionFactory,
    FormFactory,
    FormStepFactory,
    FormVariableFactory,
)


@contextmanager
def assert_execution_time(test_case: unittest.TestCase, *, seconds: int | float):
    start_time = timeit.default_timer()
    yield
    # in fractional seconds
    execution_time = timeit.default_timer() - start_time
    test_case.assertLess(
        execution_time,
        seconds,
        f"Execution took too long: {execution_time:.2f}s",
    )


class FormVariableModelTests(TestCase):
    # valid cases (constraint: prefill_config_component_or_user_defined)
    def test_prefill_plugin_prefill_attribute_prefill_options_empty(self):
        # user defined
        FormVariableFactory.create(
            prefill_plugin="",
            prefill_attribute="",
            prefill_options={},
        )
        # component
        FormStepFactory.create(
            form_definition__configuration={
                "components": [
                    {
                        "type": "textfield",
                        "key": "test-key",
                        "label": "Test label",
                        "prefill": {"plugin": "", "attribute": ""},
                    }
                ]
            }
        )

    def test_prefill_options_empty(self):
        FormVariableFactory.create(
            prefill_plugin="demo",
            prefill_attribute="demo",
            prefill_options={},
        )

    def test_prefill_attribute_empty(self):
        FormVariableFactory.create(
            prefill_plugin="demo",
            prefill_attribute="",
            prefill_options={"variables_mapping": [{"variable_key": "data"}]},
        )

    # invalid cases (constraint: prefill_config_component_or_user_defined)
    def test_prefill_plugin_prefill_attribute_empty(self):
        with self.assertRaises(IntegrityError):
            FormVariableFactory.create(
                prefill_plugin="",
                prefill_attribute="",
                prefill_options={"variables_mapping": [{"variable_key": "data"}]},
            )

    def test_prefill_plugin_prefill_options_empty(self):
        with self.assertRaises(IntegrityError):
            FormVariableFactory.create(
                prefill_plugin="",
                prefill_attribute="demo",
                prefill_options={},
            )

    def test_prefill_plugin_prefill_attribute_prefill_options_not_empty(self):
        with self.assertRaises(IntegrityError):
            FormVariableFactory.create(
                prefill_plugin="demo",
                prefill_attribute="demo",
                prefill_options={"variables_mapping": [{"variable_key": "data"}]},
            )

    def test_prefill_attribute_prefill_options_empty(self):
        with self.assertRaises(IntegrityError):
            FormStepFactory.create(
                form_definition__configuration={
                    "components": [
                        {
                            "type": "textfield",
                            "key": "test-key",
                            "label": "Test label",
                            "prefill": {"plugin": "demo", "attribute": ""},
                        }
                    ]
                }
            )

    def test_valid_prefill_plugin_config(self):
        try:
            FormVariableFactory.create(prefill_plugin="demo", prefill_attribute="demo")
        except (ValidationError, IntegrityError) as e:
            raise self.failureException("Failed valid input") from e

    def test_service_fetch_config_and_prefill_plugin_are_mutually_exclusive(self):
        with self.assertRaises(IntegrityError):
            FormVariableFactory.create(
                service_fetch_configuration=ServiceFetchConfigurationFactory.create(),
                prefill_plugin="demo",
                prefill_attribute="demo",
            )

    def test_component_variable_without_form_definition_invalid(self):
        with self.assertRaises(IntegrityError):
            FormVariableFactory.create(
                source=FormVariableSources.component, form_definition=None
            )

    def test_variable_can_have_a_service_fetch_configuration(self):
        try:
            FormVariableFactory.create(
                service_fetch_configuration=ServiceFetchConfigurationFactory.create()
            )
        except TypeError as e:
            raise self.failureException("Failed valid input") from e

    def test_component_variable_data_type_automatically_set(self):
        form = FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition__configuration={
                "components": [
                    {
                        "type": "textfield",
                        "key": "test",
                        "label": "test",
                    }
                ]
            },
        )

        variable = form.formvariable_set.get(key="test")

        self.assertEqual("string", variable.data_type)

    def test_component_variable_initial_value_automatically_set(self):
        form = FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition__configuration={
                "components": [
                    {
                        "type": "textfield",
                        "key": "test1",
                        "label": "test1",
                        "defaultValue": "test default",
                    },
                    {
                        "type": "textfield",
                        "key": "test2",
                        "label": "test2",
                    },
                    {
                        "type": "textfield",
                        "key": "test3",
                        "label": "test3",
                        "defaultValue": "",
                    },
                ]
            },
        )

        variable1 = form.formvariable_set.get(key="test1")
        variable2 = form.formvariable_set.get(key="test2")
        variable3 = form.formvariable_set.get(key="test3")

        self.assertEqual(variable1.initial_value, "test default")
        # FIXME: get_cmponent_default_value just grabs `defaultValue` and falls back to
        # None
        self.assertIsNone(variable2.initial_value)
        self.assertEqual(variable3.initial_value, "")

    def test_set_variable_info_with_multiple(self):
        form = FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition__configuration={
                "components": [
                    {
                        "type": "textfield",
                        "key": "test1",
                        "label": "test1",
                        "multiple": True,
                        "defaultValue": ["test default"],
                    },
                    {
                        "type": "textfield",
                        "key": "test2",
                        "label": "test2",
                        "multiple": True,
                        "defaultValue": [],
                    },
                ]
            },
        )

        variable1 = form.formvariable_set.get(key="test1")
        variable2 = form.formvariable_set.get(key="test2")

        self.assertEqual(["test default"], variable1.initial_value)
        self.assertEqual([], variable2.initial_value)
        self.assertEqual(FormVariableDataTypes.array, variable1.data_type)
        self.assertEqual(FormVariableDataTypes.array, variable2.data_type)

    def test_variable_with_array_default_value(self):
        variable = FormVariableFactory.create(
            data_type=FormVariableDataTypes.array, initial_value=[]
        )

        self.assertEqual([], variable.get_initial_value())

    def test_user_defined_variables_cast_initial_value(self):
        values_to_try = {
            FormVariableDataTypes.string: ["", "Some value"],
            FormVariableDataTypes.boolean: ["", False, True, None],
            FormVariableDataTypes.object: ["", {}, {"some": "object"}],
            FormVariableDataTypes.array: ["", "Test", [], ["another", "test"]],
            FormVariableDataTypes.int: [None, "", 1.1, 1.0, 1],
            FormVariableDataTypes.float: [None, "", 1.4],
            FormVariableDataTypes.datetime: [
                "",
                "Invalid datetime",
                "2022-09-05",
                "2022-09-08T00:00:00+02:00",
            ],
            FormVariableDataTypes.time: [
                "",
                "invalid time",
                "11:30",
                "11:30:00",
                "2022-09-08T11:30:00+02:00",
            ],
            FormVariableDataTypes.date: [
                "",
                "Invalid date",
                "2022-09-05",
                "2022-09-08T00:00:00+02:00",
            ],
        }

        expected_values = {
            FormVariableDataTypes.string: ["", "Some value"],
            FormVariableDataTypes.boolean: [False, False, True, False],
            FormVariableDataTypes.object: [{}, {}, {"some": "object"}],
            FormVariableDataTypes.array: [
                [],
                ["T", "e", "s", "t"],
                [],
                ["another", "test"],
            ],
            FormVariableDataTypes.int: [None, None, 1, 1, 1],
            FormVariableDataTypes.float: [None, None, 1.4],
            FormVariableDataTypes.datetime: [
                None,
                None,
                "2022-09-05",
                "2022-09-08T00:00:00+02:00",
            ],
            FormVariableDataTypes.time: [
                None,
                None,
                "11:30",
                "11:30:00",
                "2022-09-08T11:30:00+02:00",
            ],
            FormVariableDataTypes.date: [
                None,
                None,
                "2022-09-05",
                "2022-09-08T00:00:00+02:00",
            ],
        }

        for data_type, data_type_label in FormVariableDataTypes.choices:
            if data_type in (
                FormVariableDataTypes.partners,
                FormVariableDataTypes.children,
                FormVariableDataTypes.editgrid,
            ):
                # Not useful to test anything for this data type, as it is only used as
                # a subtype. The data type of these components is still an array.
                continue

            for index, initial_value in enumerate(values_to_try[data_type]):
                with self.subTest(
                    f"Data type: {data_type_label}, initial value: {initial_value}"
                ):
                    variable = FormVariableFactory.create(
                        user_defined=True,
                        initial_value=initial_value,
                        data_type=data_type,
                    )

                    self.assertEqual(
                        expected_values[data_type][index], variable.initial_value
                    )

    # To be able to test the database constraint, need to make sure that the data
    # types are not overwritten upon saving
    @patch.object(FormVariable, "check_data_type_and_initial_value", return_value=None)
    def test_data_type_and_subtype_component(self, m):
        form = FormFactory.create()
        fd = FormDefinitionFactory.create(
            configuration={
                "components": [
                    {
                        "type": "textfield",
                        "key": "textfield",
                        "label": "Textfield",
                    }
                ]
            },
        )

        with (
            self.subTest("data type array and empty subtype not allowed"),
            self.assertRaises(IntegrityError),
            transaction.atomic(),
        ):
            FormVariable.objects.create(
                form=form,
                source=FormVariableSources.component,
                form_definition=fd,
                key="textfield",
                data_type=FormVariableDataTypes.array,
                data_subtype="",
            )

        with (
            self.subTest("data type object and subtype string not allowed"),
            self.assertRaises(IntegrityError),
            transaction.atomic(),
        ):
            FormVariable.objects.create(
                form=form,
                source=FormVariableSources.component,
                form_definition=fd,
                key="textfield",
                data_type=FormVariableDataTypes.object,
                data_subtype=FormVariableDataTypes.string,
            )

        with self.subTest("data type array and subtype string allowed"):
            try:
                FormVariable.objects.create(
                    form=form,
                    source=FormVariableSources.component,
                    form_definition=fd,
                    key="textfield",
                    data_type=FormVariableDataTypes.array,
                    data_subtype=FormVariableDataTypes.string,
                )
            except IntegrityError as e:
                self.fail(f"IntegrityError raised unexpectedly: {e}")

    # To be able to test the database constraint, need to make sure that the data
    # types are not overwritten upon saving
    @patch.object(FormVariable, "check_data_type_and_initial_value", return_value=None)
    def test_data_type_partners(self, m):
        form = FormFactory.create()
        fd = FormDefinitionFactory.create(
            configuration={
                "components": [
                    {
                        "type": "textfield",
                        "key": "textfield",
                        "label": "Textfield",
                    }
                ]
            },
        )

        with (
            self.subTest("data type array and empty subtype not allowed"),
            self.assertRaises(IntegrityError),
            transaction.atomic(),
        ):
            FormVariable.objects.create(
                form=form,
                source=FormVariableSources.component,
                form_definition=fd,
                key="textfield",
                data_type=FormVariableDataTypes.partners,
                data_subtype="",
            )

    def test_data_type_and_subtype_user_defined(self):
        with self.subTest("data type array and empty subtype"):
            try:
                FormVariableFactory.create(
                    data_type=FormVariableDataTypes.array,
                    data_subtype="",
                    source=FormVariableSources.user_defined,
                )
            except IntegrityError as e:
                self.fail(f"IntegrityError raised unexpectedly: {e}")

        with self.subTest("data type object and subtype string"):
            try:
                FormVariableFactory.create(
                    data_type=FormVariableDataTypes.object,
                    data_subtype=FormVariableDataTypes.string,
                    source=FormVariableSources.user_defined,
                )
            except IntegrityError as e:
                self.fail(f"IntegrityError raised unexpectedly: {e}")


class CommunicationPreferencesPrefillFormVariableModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.customer_interactions_config = (
            CustomerInteractionsAPIGroupConfigFactory.create()
        )

    def test_create_multiple_prefill_variables_for_same_profile_component(self):
        form = FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition__configuration={
                "components": [
                    {
                        "key": "profile",
                        "type": "customerProfile",
                        "label": "Profile",
                        "shouldUpdateCustomerData": True,
                        "digitalAddressTypes": ["email", "phoneNumber"],
                    }
                ]
            },
        )

        # The first prefill variable can be created
        FormVariableFactory.create(
            key="empty-preferences",
            form=form,
            user_defined=True,
            data_type=FormVariableDataTypes.object,
            prefill_plugin=COMMUNICATION_PREFERENCES_PLUGIN_IDENTIFIER,
            prefill_options={
                "customer_interactions_api_group": self.customer_interactions_config.identifier,
                "profile_form_variable": "profile",
            },
        )

        # Each combination of form, profile component must be unique for this prefill plugin.
        # Trying to create a second prefill variable for the same component will raise an
        # IntegrityError.
        with self.assertRaises(IntegrityError):
            FormVariableFactory.create(
                key="empty-preferences",
                form=form,
                user_defined=True,
                data_type=FormVariableDataTypes.object,
                prefill_plugin=COMMUNICATION_PREFERENCES_PLUGIN_IDENTIFIER,
                prefill_options={
                    "customer_interactions_api_group": self.customer_interactions_config.identifier,
                    "profile_form_variable": "profile",
                },
            )

    def test_create_multiple_prefill_variables_for_different_profile_components(self):
        form = FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition__configuration={
                "components": [
                    {
                        "key": "profile",
                        "type": "customerProfile",
                        "label": "Profile",
                        "shouldUpdateCustomerData": True,
                        "digitalAddressTypes": ["email", "phoneNumber"],
                    },
                    {
                        "key": "profile2",
                        "type": "customerProfile",
                        "label": "Profile",
                        "shouldUpdateCustomerData": True,
                        "digitalAddressTypes": ["email", "phoneNumber"],
                    },
                ]
            },
        )

        # The first prefill variable can be created
        FormVariableFactory.create(
            key="empty-preferences",
            form=form,
            user_defined=True,
            data_type=FormVariableDataTypes.object,
            prefill_plugin=COMMUNICATION_PREFERENCES_PLUGIN_IDENTIFIER,
            prefill_options={
                "customer_interactions_api_group": self.customer_interactions_config.identifier,
                "profile_form_variable": "profile",
            },
        )

        # The second prefill variable can also be created, as it's meant for a different component
        with self.assertRaises(IntegrityError):
            FormVariableFactory.create(
                key="empty-preferences",
                form=form,
                user_defined=True,
                data_type=FormVariableDataTypes.object,
                prefill_plugin=COMMUNICATION_PREFERENCES_PLUGIN_IDENTIFIER,
                prefill_options={
                    "customer_interactions_api_group": self.customer_interactions_config.identifier,
                    "profile_form_variable": "profile2",
                },
            )

    def test_create_multiple_prefill_variables_for_same_profile_component_on_different_forms(
        self,
    ):
        formDefinition = FormDefinitionFactory.create(
            configuration={
                "components": [
                    {
                        "key": "profile",
                        "type": "customerProfile",
                        "label": "Profile",
                        "shouldUpdateCustomerData": True,
                        "digitalAddressTypes": ["email", "phoneNumber"],
                    },
                ]
            }
        )
        form1 = FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition=formDefinition,
        )
        form2 = FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition=formDefinition,
        )

        # Creating form variable for form 1
        FormVariableFactory.create(
            key="empty-preferences",
            form=form1,
            user_defined=True,
            data_type=FormVariableDataTypes.object,
            prefill_plugin=COMMUNICATION_PREFERENCES_PLUGIN_IDENTIFIER,
            prefill_options={
                "customer_interactions_api_group": self.customer_interactions_config.identifier,
                "profile_form_variable": "profile",
            },
        )

        # Creating form variable for form 2
        FormVariableFactory.create(
            key="empty-preferences",
            form=form2,
            user_defined=True,
            data_type=FormVariableDataTypes.object,
            prefill_plugin=COMMUNICATION_PREFERENCES_PLUGIN_IDENTIFIER,
            prefill_options={
                "customer_interactions_api_group": self.customer_interactions_config.identifier,
                "profile_form_variable": "profile",
            },
        )


class FormVariableManagerTests(TestCase):
    @tag("gh-5084", "slow")
    def test_performance_upsert_single_form_definition(self):
        many_components = [
            {
                "type": "textfield",
                "key": f"component-{i}",
                "label": f"Field {i}",
                "id": f"comp{i}",
                "prefill": {
                    "plugin": "demo",
                    "attribute": "random",
                    "identifierRole": IdentifierRoles.main,
                },
            }
            for i in range(1000)
        ]
        fd = FormDefinition.objects.create(
            slug="slak",
            configuration={"components": many_components},
            is_reusable=False,
        )
        form = FormFactory.create()
        FormStep.objects.create(form=form, form_definition=fd, order=0, slug="slak")
        assert not FormVariable.objects.exists()

        with (
            self.subTest("initial inserts"),
            # 5 seconds is giving *a lot* of credit, but before the performance patch
            # this was taking 10+ seconds. In isolation, this takes 100-400ms.
            assert_execution_time(self, seconds=5),
        ):
            FormVariable.objects.synchronize_for(fd)

        self.assertEqual(FormVariable.objects.count(), 1000)  # 1000 records created

        with (
            self.subTest("re-sync"),
            # this should not take any time at all because no database IO is expected
            # since nothing changed
            assert_execution_time(self, seconds=2),
        ):
            FormVariable.objects.synchronize_for(fd)

        # no new records created
        self.assertEqual(FormVariable.objects.count(), 1000)

    @tag("gh-5084", "slow")
    def test_performance_upsert_reusable_form_definition(self):
        many_components = [
            {
                "type": "textfield",
                "key": f"component-{i}",
                "label": f"Field {i}",
                "id": f"comp{i}",
            }
            for i in range(100)
        ]
        fd = FormDefinition.objects.create(
            slug="slak",
            configuration={"components": many_components},
            is_reusable=True,
        )
        forms = FormFactory.create_batch(10)
        for form in forms:
            FormStep.objects.create(form=form, form_definition=fd, order=0, slug="slak")
        assert not FormVariable.objects.exists()

        with (
            self.subTest("initial inserts"),
            # it's mostly the number of components that causes performance issues, not
            # necessarily the number of forms that use the form definition
            assert_execution_time(self, seconds=3),
        ):
            FormVariable.objects.synchronize_for(fd)

        self.assertEqual(FormVariable.objects.count(), 1000)  # 1000 records created

        with self.subTest("update some components"):
            # remove 10
            fd.configuration["components"] = fd.configuration["components"][:90]
            # update 10
            for i in range(10, 20):
                fd.configuration["components"][i]["label"] = f"Updated field {i}"
            # insert 10 new ones
            for i in range(0, 10):
                fd.configuration["components"].append(
                    {
                        "type": "textfield",
                        "key": f"new-component-{i}",
                        "label": f"New field {i}",
                        "id": f"newComp{i}",
                    }
                )
            fd.save()

            with (
                self.subTest("initial inserts"),
                # it's mostly the number of components that causes performance issues, not
                # necessarily the number of forms that use the form definition
                assert_execution_time(self, seconds=3),
            ):
                FormVariable.objects.synchronize_for(fd)

            self.assertEqual(
                FormVariable.objects.count(), 1000
            )  # 1000 records still exist
            self.assertEqual(FormVariable.objects.filter(key="component-5").count(), 10)
            self.assertFalse(FormVariable.objects.filter(key="component-95").exists())
            fv_14 = FormVariable.objects.filter(key="component-14").order_by("?")[0]
            self.assertEqual(fv_14.name, "Updated field 14")

    def test_synchronize_for_correctness(self):
        """
        Assert that creating form variables from a FD produces correct results.

        We have some risky performance-critical code in synchronize_for that can
        possibly lead to wrong result if held the wrong way. This test tries to prevent
        such mistakes.
        """
        fd = FormDefinitionFactory.create(
            configuration={
                "components": [
                    {
                        "type": "date",
                        "key": "aDate",
                        "label": "A date",
                        "prefill": {
                            "plugin": "aPlugin",
                            "attribute": "anAttribute",
                        },
                        "defaultValue": "2025-01-01",
                        "isSensitiveData": True,
                    },
                    {
                        "type": "selectboxes",
                        "key": "aSelectboxes",
                        "values": [{"value": "foo", "label": "Foo"}],
                        "label": "Some selectboxes",
                        "defaultValue": {"foo": True},
                    },
                    {
                        "type": "textfield",
                        "key": "textfield",
                        "label": "Textfield",
                        "multiple": False,
                    },
                ]
            }
        )
        step1 = FormStepFactory.create(form_definition=fd)
        step2 = FormStepFactory.create(form_definition=fd)
        assert step1.form != step2.form

        with self.subTest("assert creation"):
            # the factory already implicitly calls the synchronize_for, but let's make it
            # super explicit
            FormVariable.objects.synchronize_for(fd)

            form_variables = FormVariable.objects.all()
            self.assertEqual(len(form_variables), 6)  # 2 for each form (step)
            step1_variables = {
                variable.key: variable
                for variable in form_variables
                if variable.form == step1.form
            }
            step2_variables = {
                variable.key: variable
                for variable in form_variables
                if variable.form == step1.form
            }
            self.assertEqual(step1_variables.keys(), step2_variables.keys())

            for container in (step1_variables, step2_variables):
                with self.subTest("date variable"):
                    date_variable = container["aDate"]
                    self.assertEqual(date_variable.form_definition, fd)
                    self.assertEqual(date_variable.name, "A date")
                    self.assertEqual(
                        date_variable.source, FormVariableSources.component
                    )
                    self.assertIsNone(date_variable.service_fetch_configuration)
                    self.assertEqual(date_variable.prefill_plugin, "aPlugin")
                    self.assertEqual(date_variable.prefill_attribute, "anAttribute")
                    self.assertEqual(
                        date_variable.prefill_identifier_role, IdentifierRoles.main
                    )
                    self.assertEqual(date_variable.prefill_options, {})
                    self.assertEqual(
                        date_variable.data_type, FormVariableDataTypes.date
                    )
                    self.assertEqual(date_variable.data_subtype, "")
                    self.assertEqual(date_variable.data_format, "")
                    self.assertTrue(date_variable.is_sensitive_data)
                    self.assertEqual(date_variable.initial_value, "2025-01-01")

                with self.subTest("selectboxes variable"):
                    date_variable = container["aSelectboxes"]
                    self.assertEqual(date_variable.form_definition, fd)
                    self.assertEqual(date_variable.name, "Some selectboxes")
                    self.assertEqual(
                        date_variable.source, FormVariableSources.component
                    )
                    self.assertIsNone(date_variable.service_fetch_configuration)
                    self.assertEqual(date_variable.prefill_plugin, "")
                    self.assertEqual(date_variable.prefill_attribute, "")
                    self.assertEqual(
                        date_variable.prefill_identifier_role, IdentifierRoles.main
                    )
                    self.assertEqual(date_variable.prefill_options, {})
                    self.assertEqual(
                        date_variable.data_type, FormVariableDataTypes.object
                    )
                    self.assertEqual(date_variable.data_subtype, "")
                    self.assertEqual(date_variable.data_format, "")
                    self.assertFalse(date_variable.is_sensitive_data)
                    self.assertEqual(date_variable.initial_value, {"foo": True})

                with self.subTest("textfield variable"):
                    textfield_variable = container["textfield"]
                    self.assertEqual(textfield_variable.form_definition, fd)
                    self.assertEqual(textfield_variable.name, "Textfield")
                    self.assertEqual(
                        textfield_variable.source, FormVariableSources.component
                    )
                    self.assertIsNone(textfield_variable.service_fetch_configuration)
                    self.assertEqual(textfield_variable.prefill_plugin, "")
                    self.assertEqual(textfield_variable.prefill_attribute, "")
                    self.assertEqual(
                        textfield_variable.prefill_identifier_role, IdentifierRoles.main
                    )
                    self.assertEqual(textfield_variable.prefill_options, {})
                    self.assertEqual(
                        textfield_variable.data_type, FormVariableDataTypes.string
                    )
                    self.assertEqual(textfield_variable.data_subtype, "")
                    self.assertEqual(textfield_variable.data_format, "")
                    self.assertFalse(textfield_variable.is_sensitive_data)
                    self.assertEqual(textfield_variable.initial_value, "")

        # update some components, remove one and add a new one
        with self.subTest("update form definition"):
            fd.configuration = {
                "components": [
                    # updated
                    {
                        "type": "number",
                        "key": "aDate",
                        "label": "Changed name",
                        "defaultValue": 42,
                    },
                    # replaces selectboxes
                    {
                        "type": "editgrid",
                        "key": "repeatingGroup",
                        "label": "A repeating group",
                        "groupLabel": "Item",
                        "components": [
                            {
                                "type": "selectboxes",
                                "key": "aSelectboxes",
                                "values": [{"value": "foo", "label": "Foo"}],
                                "label": "Some selectboxes",
                                "defaultValue": {"foo": True},
                            },
                        ],
                    },
                    # updated multiple property
                    {
                        "type": "textfield",
                        "key": "textfield",
                        "label": "Textfield",
                        "multiple": True,
                        "defaultValue": [],
                    },
                ]
            }
            fd.save()

            FormVariable.objects.synchronize_for(fd)

            form_variables = FormVariable.objects.all()
            self.assertEqual(len(form_variables), 6)  # 2 for each form (step)
            step1_variables = {
                variable.key: variable
                for variable in form_variables
                if variable.form == step1.form
            }
            step2_variables = {
                variable.key: variable
                for variable in form_variables
                if variable.form == step1.form
            }
            self.assertEqual(step1_variables.keys(), step2_variables.keys())
            for container in (step1_variables, step2_variables):
                with self.subTest("'date' variable"):
                    date_variable = container["aDate"]
                    self.assertEqual(date_variable.form_definition, fd)
                    self.assertEqual(date_variable.name, "Changed name")
                    self.assertEqual(
                        date_variable.source, FormVariableSources.component
                    )
                    self.assertIsNone(date_variable.service_fetch_configuration)
                    self.assertEqual(date_variable.prefill_plugin, "")
                    self.assertEqual(date_variable.prefill_attribute, "")
                    self.assertEqual(
                        date_variable.prefill_identifier_role, IdentifierRoles.main
                    )
                    self.assertEqual(date_variable.prefill_options, {})
                    self.assertEqual(
                        date_variable.data_type, FormVariableDataTypes.float
                    )
                    self.assertEqual(date_variable.data_format, "")
                    self.assertFalse(date_variable.is_sensitive_data)
                    self.assertEqual(date_variable.initial_value, 42)

                with self.subTest("editgrid variable"):
                    date_variable = container["repeatingGroup"]
                    self.assertEqual(date_variable.form_definition, fd)
                    self.assertEqual(date_variable.name, "A repeating group")
                    self.assertEqual(
                        date_variable.source, FormVariableSources.component
                    )
                    self.assertIsNone(date_variable.service_fetch_configuration)
                    self.assertEqual(date_variable.prefill_plugin, "")
                    self.assertEqual(date_variable.prefill_attribute, "")
                    self.assertEqual(
                        date_variable.prefill_identifier_role, IdentifierRoles.main
                    )
                    self.assertEqual(date_variable.prefill_options, {})
                    self.assertEqual(
                        date_variable.data_type, FormVariableDataTypes.array
                    )
                    self.assertEqual(date_variable.data_format, "")
                    self.assertFalse(date_variable.is_sensitive_data)
                    self.assertIsNone(date_variable.initial_value)

                with self.subTest("textfield variable"):
                    textfield_variable = container["textfield"]
                    self.assertEqual(textfield_variable.form_definition, fd)
                    self.assertEqual(textfield_variable.name, "Textfield")
                    self.assertEqual(
                        textfield_variable.source, FormVariableSources.component
                    )
                    self.assertIsNone(textfield_variable.service_fetch_configuration)
                    self.assertEqual(textfield_variable.prefill_plugin, "")
                    self.assertEqual(textfield_variable.prefill_attribute, "")
                    self.assertEqual(
                        textfield_variable.prefill_identifier_role, IdentifierRoles.main
                    )
                    self.assertEqual(textfield_variable.prefill_options, {})
                    self.assertEqual(
                        textfield_variable.data_type, FormVariableDataTypes.array
                    )
                    self.assertEqual(
                        textfield_variable.data_subtype, FormVariableDataTypes.string
                    )
                    self.assertEqual(textfield_variable.data_format, "")
                    self.assertFalse(textfield_variable.is_sensitive_data)
                    self.assertEqual(textfield_variable.initial_value, [])

    def test_with_components_which_do_not_hold_submission_data(self):
        """
        Assert that no form variables are created for components which do not hold
        submission data.
        """
        fd = FormDefinitionFactory.create(
            configuration={
                "components": [
                    {
                        "type": "content",
                        "key": "content",
                        "label": "Content",
                        "html": "<p>Some HTML</p>",
                    },
                    {
                        "type": "fieldset",
                        "key": "fieldset",
                        "label": "Fieldset",
                        "components": [
                            {
                                "type": "coSign",
                                "key": "coSign",
                                "label": "Legacy cosign",
                                "authPlugin": "digid",
                            }
                        ],
                    },
                    {
                        "type": "columns",
                        "key": "columns",
                        "label": "Columns",
                        "columns": [
                            {
                                "size": 1,
                                "components": [
                                    {
                                        "key": "softRequiredErrors",
                                        "type": "softRequiredErrors",
                                        "html": "<p>Some error</p>",
                                        "label": "Soft required errors",
                                    }
                                ],
                            }
                        ],
                    },
                ]
            }
        )
        FormStepFactory.create(form_definition=fd)

        # the factory already implicitly calls the synchronize_for, but let's make it
        # super explicit
        FormVariable.objects.synchronize_for(fd)
        self.assertEqual(0, FormVariable.objects.count())

    def test_with_component_that_holds_submission_data(self):
        """
        Assert that fields that holds submission data inside a layout component does
        have its variable created.
        """
        fd = FormDefinitionFactory.create(
            configuration={
                "components": [
                    {
                        "type": "fieldset",
                        "key": "fieldset",
                        "label": "Fieldset",
                        "components": [
                            {
                                "type": "textfield",
                                "key": "textfield",
                                "label": "Textfield",
                            }
                        ],
                    },
                ]
            }
        )
        FormStepFactory.create(form_definition=fd)
        # Note that the factory already implicitly calls the synchronize_for, but let's
        # make it super explicit
        FormVariable.objects.synchronize_for(fd)

        form_variables = FormVariable.objects.all()
        self.assertEqual(1, len(form_variables))
        self.assertEqual("textfield", form_variables[0].key)
