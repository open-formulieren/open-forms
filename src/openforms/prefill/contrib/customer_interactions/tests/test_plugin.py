from django.test import TestCase

from openforms.authentication.constants import AuthAttribute
from openforms.contrib.customer_interactions.tests.factories import (
    CustomerInteractionsAPIGroupConfigFactory,
)
from openforms.formio.typing.custom import SupportedChannels
from openforms.forms.tests.factories import (
    FormFactory,
    FormVariableFactory,
)
from openforms.submissions.tests.factories import SubmissionFactory
from openforms.utils.tests.vcr import OFVCRMixin
from openforms.variables.constants import FormVariableDataTypes

from ....service import prefill_variables
from ..constants import PLUGIN_IDENTIFIER
from ..plugin import CommunicationPreferences


class CommunicationPreferencesTests(OFVCRMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.customer_interactions_config = (
            CustomerInteractionsAPIGroupConfigFactory.create(
                for_test_docker_compose=True
            )
        )

    def test_prefill_values_authenticated_with_bsn_found(self):
        profile_channels: list[SupportedChannels] = ["email", "phoneNumber"]
        form = FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition__configuration={
                "components": [
                    {
                        "key": "profile",
                        "type": "customerProfile",
                        "label": "Profile",
                        "digitalAddressTypes": profile_channels,
                        "shouldUpdateCustomerData": True,
                    }
                ],
            },
        )
        FormVariableFactory.create(
            key="communication-preferences",
            form=form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "customer_interactions_api_group": self.customer_interactions_config.identifier,
                "profile_form_variable": "profile",
            },
        )
        submission = SubmissionFactory.create(
            auth_info__value="123456782",
            auth_info__attribute=AuthAttribute.bsn,
            form=form,
        )
        assert submission.is_authenticated

        prefill_variables(submission=submission)
        state = submission.variables_state

        expected = [
            {
                "type": "email",
                "options": [
                    {
                        "address": "portaalvoorkeur-2@example.com",
                        "verification_date": None,
                        "reference": "",
                    },
                    {
                        "address": "portaalvoorkeur-1@example.com",
                        "verification_date": None,
                        "reference": "portaalvoorkeur",
                    },
                    {
                        "address": "verified@email.com",
                        "verification_date": "2025-09-09",
                        "reference": "",
                    },
                    {
                        "address": "john.smith@gmail.com",
                        "verification_date": None,
                        "reference": "",
                    },
                    {
                        "address": "john.smith@gmail.com",
                        "verification_date": "2026-09-09",
                        "reference": "",
                    },
                    {
                        "address": "someemail@example.org",
                        "verification_date": None,
                        "reference": "",
                    },
                    {
                        "address": "devilkiller@example.org",
                        "verification_date": None,
                        "reference": "",
                    },
                    {
                        "address": "john.smith@gmail.com",
                        "verification_date": None,
                        "reference": "",
                    },
                ],
                "preferred": "john.smith@gmail.com",
            },
            {
                "type": "phoneNumber",
                "options": [
                    {
                        "address": "0612332143",
                        "verification_date": None,
                        "reference": "portaalvoorkeur",
                    },
                    {
                        "address": "0612345678",
                        "verification_date": None,
                        "reference": "",
                    },
                    {
                        "address": "0687654321",
                        "verification_date": None,
                        "reference": "",
                    },
                    {
                        "address": "0612345678",
                        "verification_date": None,
                        "reference": "",
                    },
                ],
                "preferred": "0612345678",
            },
        ]
        self.assertEqual(state.variables["communication-preferences"].value, expected)

    def test_prefill_values_authenticated_with_bsn_not_found(self):
        profile_channels: list[SupportedChannels] = ["email", "phoneNumber"]
        form = FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition__configuration={
                "components": [
                    {
                        "key": "profile",
                        "type": "customerProfile",
                        "label": "Profile",
                        "digitalAddressTypes": profile_channels,
                        "shouldUpdateCustomerData": True,
                    }
                ],
            },
        )
        FormVariableFactory.create(
            key="communication-preferences",
            form=form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "customer_interactions_api_group": self.customer_interactions_config.identifier,
                "profile_form_variable": "profile",
            },
        )
        submission = SubmissionFactory.create(
            auth_info__value="123456780",
            auth_info__attribute=AuthAttribute.bsn,
            form=form,
        )
        assert submission.is_authenticated

        prefill_variables(submission=submission)
        state = submission.variables_state

        self.assertEqual(state.variables["communication-preferences"].value, [])

    def test_prefill_values_authenticated_with_kvk_found(self):
        profile_channels: list[SupportedChannels] = ["email", "phoneNumber"]
        form = FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition__configuration={
                "components": [
                    {
                        "key": "profile",
                        "type": "customerProfile",
                        "label": "Profile",
                        "digitalAddressTypes": profile_channels,
                        "shouldUpdateCustomerData": True,
                    }
                ],
            },
        )
        FormVariableFactory.create(
            key="communication-preferences",
            form=form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "customer_interactions_api_group": self.customer_interactions_config.identifier,
                "profile_form_variable": "profile",
            },
        )
        submission = SubmissionFactory.create(
            auth_info__value="12345678",
            auth_info__attribute=AuthAttribute.kvk,
            form=form,
        )
        assert submission.is_authenticated

        prefill_variables(submission=submission)
        state = submission.variables_state

        expected = [
            {
                "type": "email",
                "options": [
                    {
                        "address": "maykinmail@test.com",
                        "verification_date": None,
                        "reference": "",
                    }
                ],
                "preferred": "maykinmail@test.com",
            },
            {
                "type": "phoneNumber",
                "options": [
                    {
                        "address": "0612345678",
                        "verification_date": None,
                        "reference": "",
                    },
                ],
                "preferred": "0612345678",
            },
        ]
        self.assertEqual(state.variables["communication-preferences"].value, expected)

    def test_prefill_values_authenticated_with_kvk_not_found(self):
        profile_channels: list[SupportedChannels] = ["email", "phoneNumber"]
        form = FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition__configuration={
                "components": [
                    {
                        "key": "profile",
                        "type": "customerProfile",
                        "label": "Profile",
                        "digitalAddressTypes": profile_channels,
                        "shouldUpdateCustomerData": True,
                    }
                ],
            },
        )
        FormVariableFactory.create(
            key="communication-preferences",
            form=form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "customer_interactions_api_group": self.customer_interactions_config.identifier,
                "profile_form_variable": "profile",
            },
        )
        submission = SubmissionFactory.create(
            auth_info__value="00123456",
            auth_info__attribute=AuthAttribute.kvk,
            form=form,
        )
        assert submission.is_authenticated

        prefill_variables(submission=submission)
        state = submission.variables_state

        self.assertEqual(state.variables["communication-preferences"].value, [])

    def test_prefill_values_not_authenticated(self):
        profile_channels: list[SupportedChannels] = ["email", "phoneNumber"]
        form = FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition__configuration={
                "components": [
                    {
                        "key": "profile",
                        "type": "customerProfile",
                        "label": "Profile",
                        "digitalAddressTypes": profile_channels,
                        "shouldUpdateCustomerData": True,
                    }
                ],
            },
        )
        FormVariableFactory.create(
            key="communication-preferences",
            form=form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "customer_interactions_api_group": self.customer_interactions_config.identifier,
                "profile_form_variable": "profile",
            },
        )
        submission = SubmissionFactory.create(form=form)
        assert not submission.is_authenticated

        prefill_variables(submission=submission)
        state = submission.variables_state

        self.assertEqual(state.variables["communication-preferences"].value, [])

    def test_prefill_values_for_email(self):
        profile_channels: list[SupportedChannels] = ["email"]
        form = FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition__configuration={
                "components": [
                    {
                        "key": "emailProfile",
                        "type": "customerProfile",
                        "label": "Email profile",
                        "digitalAddressTypes": profile_channels,
                        "shouldUpdateCustomerData": True,
                    }
                ],
            },
        )
        FormVariableFactory.create(
            key="email-preferences",
            form=form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "customer_interactions_api_group": self.customer_interactions_config.identifier,
                "profile_form_variable": "emailProfile",
            },
        )
        submission = SubmissionFactory.create(
            auth_info__value="123456782",
            auth_info__attribute=AuthAttribute.bsn,
            form=form,
        )
        assert submission.is_authenticated

        prefill_variables(submission=submission)
        state = submission.variables_state

        expected = [
            {
                "type": "email",
                "options": [
                    {
                        "address": "portaalvoorkeur-2@example.com",
                        "verification_date": None,
                        "reference": "",
                    },
                    {
                        "address": "portaalvoorkeur-1@example.com",
                        "verification_date": None,
                        "reference": "portaalvoorkeur",
                    },
                    {
                        "address": "verified@email.com",
                        "verification_date": "2025-09-09",
                        "reference": "",
                    },
                    {
                        "address": "john.smith@gmail.com",
                        "verification_date": None,
                        "reference": "",
                    },
                    {
                        "address": "john.smith@gmail.com",
                        "verification_date": "2026-09-09",
                        "reference": "",
                    },
                    {
                        "address": "someemail@example.org",
                        "verification_date": None,
                        "reference": "",
                    },
                    {
                        "address": "devilkiller@example.org",
                        "verification_date": None,
                        "reference": "",
                    },
                    {
                        "address": "john.smith@gmail.com",
                        "verification_date": None,
                        "reference": "",
                    },
                ],
                "preferred": "john.smith@gmail.com",
            }
        ]
        self.assertEqual(state.variables["email-preferences"].value, expected)

    def test_prefill_values_for_phone_number(self):
        profile_channels: list[SupportedChannels] = ["phoneNumber"]
        form = FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition__configuration={
                "components": [
                    {
                        "key": "phoneNumberProfile",
                        "type": "customerProfile",
                        "label": "Phone Number profile",
                        "digitalAddressTypes": profile_channels,
                        "shouldUpdateCustomerData": True,
                    }
                ],
            },
        )
        FormVariableFactory.create(
            key="phone-number-preferences",
            form=form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "customer_interactions_api_group": self.customer_interactions_config.identifier,
                "profile_form_variable": "phoneNumberProfile",
            },
        )
        submission = SubmissionFactory.create(
            auth_info__value="123456782",
            auth_info__attribute=AuthAttribute.bsn,
            form=form,
        )
        assert submission.is_authenticated

        prefill_variables(submission=submission)
        state = submission.variables_state

        expected = [
            {
                "type": "phoneNumber",
                "options": [
                    {
                        "address": "0612332143",
                        "verification_date": None,
                        "reference": "portaalvoorkeur",
                    },
                    {
                        "address": "0612345678",
                        "verification_date": None,
                        "reference": "",
                    },
                    {
                        "address": "0687654321",
                        "verification_date": None,
                        "reference": "",
                    },
                    {
                        "address": "0612345678",
                        "verification_date": None,
                        "reference": "",
                    },
                ],
                "preferred": "0612345678",
            }
        ]
        self.assertEqual(state.variables["phone-number-preferences"].value, expected)

    def test_prefill_values_no_channel(self):
        form = FormFactory.create(
            generate_minimal_setup=True,
            formstep__form_definition__configuration={
                "components": [
                    {
                        "key": "EmptyProfile",
                        "type": "customerProfile",
                        "label": "Empty profile",
                        "digitalAddressTypes": [],
                        "shouldUpdateCustomerData": True,
                    }
                ],
            },
        )
        FormVariableFactory.create(
            key="empty-preferences",
            form=form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "customer_interactions_api_group": self.customer_interactions_config.identifier,
                "profile_form_variable": "EmptyProfile",
            },
        )
        submission = SubmissionFactory.create(
            auth_info__value="123456782",
            auth_info__attribute=AuthAttribute.bsn,
            form=form,
        )
        assert submission.is_authenticated

        prefill_variables(submission=submission)
        state = submission.variables_state

        self.assertEqual(state.variables["empty-preferences"].value, [])


class CommunicationPreferencesVendorHintTests(TestCase):
    def test_get_vendor_hint_uses_service_api_root(self):
        group = CustomerInteractionsAPIGroupConfigFactory.create(
            customer_interactions_service__api_root="https://klant.example/api/"
        )
        plugin = CommunicationPreferences(PLUGIN_IDENTIFIER)
        serializer = plugin.options(
            data={
                "customer_interactions_api_group": group.identifier,
                "profile_form_variable": "profile",
            }
        )
        serializer.is_valid(raise_exception=True)

        self.assertEqual(
            list(plugin.get_vendor_hints(serializer.validated_data)),
            ["https://klant.example/api/"],
        )
