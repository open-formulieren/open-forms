from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, TestCase

import requests_mock
import time_machine
from zgw_consumers.constants import AuthTypes
from zgw_consumers.test.factories import ServiceFactory

from openforms.authentication.constants import AuthAttribute
from openforms.config.constants import FamilyMembersDataAPIChoices
from openforms.config.models import GlobalConfiguration
from openforms.contrib.haal_centraal.constants import BRPVersions
from openforms.contrib.haal_centraal.models import HaalCentraalConfig
from openforms.forms.tests.factories import FormVariableFactory
from openforms.logging.tests.utils import disable_timelinelog
from openforms.pre_requests.base import PreRequestHookBase
from openforms.pre_requests.registry import Registry
from openforms.prefill.service import prefill_variables
from openforms.submissions.tests.factories import SubmissionFactory
from openforms.utils.tests.vcr import OFVCRMixin
from openforms.variables.constants import FormVariableDataTypes
from stuf.constants import EndpointType
from stuf.stuf_bg.models import StufBGConfig
from stuf.stuf_bg.tests.mixins import StUFBGAssertionsMixin
from stuf.tests.factories import StufServiceFactory

from ....registry import register
from ..constants import FamilyMembersTypeChoices
from ..plugin import PLUGIN_IDENTIFIER, FamilyMembersPrefill

plugin = register[PLUGIN_IDENTIFIER]


class FamilyMembersPrefillPluginHCV2Tests(OFVCRMixin, TestCase):
    """This test case requires the HaalCentraal BRP API to be running.
    See the relevant Docker compose in the ``docker/`` folder.

    Note: please ensure that all patches to the test data have been applied. See the
    README.md file of the relevant container.
    """

    def setUp(self):
        super().setUp()

        hc_config = HaalCentraalConfig(
            brp_personen_service=ServiceFactory.build(
                api_root="http://localhost:5010/haalcentraal/api/brp/",
                auth_type=AuthTypes.no_auth,
            ),
            brp_personen_version=BRPVersions.v20,
        )
        hc_config_patcher = patch(
            "openforms.contrib.haal_centraal.clients.HaalCentraalConfig.get_solo",
            return_value=hc_config,
        )
        global_config = GlobalConfiguration(
            family_members_data_api=FamilyMembersDataAPIChoices.haal_centraal
        )
        global_config_patcher = patch(
            "openforms.config.models.GlobalConfiguration.get_solo",
            return_value=global_config,
        )
        hc_config_patcher.start()
        global_config_patcher.start()
        self.addCleanup(hc_config_patcher.stop)
        self.addCleanup(global_config_patcher.stop)

    def test_partners_prefill_happy_flow(self):
        submission = SubmissionFactory.from_components(
            auth_info__value="999970124",
            auth_info__attribute=AuthAttribute.bsn,
            components_list=[
                {
                    "key": "hc_prefill_partners_mutable",
                    "type": "partners",
                    "label": "Partners",
                },
            ],
        )
        FormVariableFactory.create(
            key="hc_prefill_partners_immutable",
            form=submission.form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "type": "partners",
                "mutable_data_form_variable": "hc_prefill_partners_mutable",
                "min_age": None,
                "max_age": None,
            },
        )

        prefill_variables(submission=submission)
        state = submission.variables_state

        expected_data = [
            {
                "bsn": "999970136",
                "firstNames": "Pia",
                "initials": "P.",
                "affixes": "",
                "lastName": "Pauw",
                "dateOfBirth": "1989-04-01",
                "dateOfBirthPrecision": "date",
            }
        ]

        self.assertEqual(
            state.variables["hc_prefill_partners_mutable"].value, expected_data
        )
        self.assertEqual(
            state.variables["hc_prefill_partners_immutable"].value, expected_data
        )

    def test_children_prefill_happy_flow(self):
        submission = SubmissionFactory.from_components(
            auth_info__value="999970124",
            auth_info__attribute=AuthAttribute.bsn,
            components_list=[
                {
                    "key": "hc_prefill_children_mutable",
                    "type": "children",
                    "label": "Children",
                },
            ],
        )
        FormVariableFactory.create(
            key="hc_prefill_children_immutable",
            form=submission.form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "mutable_data_form_variable": "hc_prefill_children_mutable",
                "type": "children",
                "min_age": None,
                "max_age": None,
            },
        )

        prefill_variables(submission=submission)
        state = submission.variables_state

        expected_data = [
            {
                "bsn": "999970409",
                "firstNames": "Pero",
                "initials": "P.",
                "affixes": "van",
                "lastName": "Paassen",
                "dateOfBirth": "2023-02-01",
                "dateOfBirthPrecision": "date",
            },
            {
                "bsn": "999970161",
                "firstNames": "Peet",
                "initials": "P.",
                "affixes": "van",
                "lastName": "Paassen",
                "dateOfBirth": "2018-12-01",
                "dateOfBirthPrecision": "date",
            },
            {
                "bsn": "999970185",
                "firstNames": "Pep",
                "initials": "P.",
                "affixes": "van",
                "lastName": "Paassen",
                "dateOfBirth": "2016-05-01",
                "dateOfBirthPrecision": "date",
            },
        ]

        self.assertEqual(
            state.variables["hc_prefill_children_mutable"].value, expected_data
        )
        self.assertEqual(
            state.variables["hc_prefill_children_immutable"].value, expected_data
        )

    def test_children_filtered_by_age(self):
        submission = SubmissionFactory.from_components(
            auth_info__value="999970124",
            auth_info__attribute=AuthAttribute.bsn,
            components_list=[
                {
                    "key": "hc_prefill_children_mutable",
                    "type": "children",
                    "label": "Children",
                },
            ],
        )
        FormVariableFactory.create(
            key="hc_prefill_children_immutable",
            form=submission.form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "mutable_data_form_variable": "hc_prefill_children_mutable",
                "type": "children",
                "min_age": 8,
                "max_age": 16,
            },
        )

        with time_machine.travel("2025-04-25T18:00:00+01:00", tick=False):
            prefill_variables(submission=submission)

        state = submission.variables_state

        expected_data = [
            {
                "bsn": "999970185",
                "firstNames": "Pep",
                "initials": "P.",
                "affixes": "van",
                "lastName": "Paassen",
                "dateOfBirth": "2016-05-01",
                "dateOfBirthPrecision": "date",
            }
        ]

        self.assertEqual(
            state.variables["hc_prefill_children_mutable"].value, expected_data
        )
        self.assertEqual(
            state.variables["hc_prefill_children_immutable"].value, expected_data
        )

    def test_children_exclude_deceased(self):
        submission = SubmissionFactory.from_components(
            auth_info__value="999970124",
            auth_info__attribute=AuthAttribute.bsn,
            components_list=[
                {
                    "key": "hc_prefill_children_mutable",
                    "type": "children",
                    "label": "Children",
                },
            ],
        )
        FormVariableFactory.create(
            key="hc_prefill_children_immutable",
            form=submission.form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "mutable_data_form_variable": "hc_prefill_children_mutable",
                "type": "children",
                "min_age": None,
                "max_age": None,
                "include_deceased": False,
            },
        )

        with time_machine.travel("2025-04-25T18:00:00+01:00", tick=False):
            prefill_variables(submission=submission)

        state = submission.variables_state

        expected_data = [
            {
                "bsn": "999970409",
                "firstNames": "Pero",
                "initials": "P.",
                "affixes": "van",
                "lastName": "Paassen",
                "dateOfBirth": "2023-02-01",
                "dateOfBirthPrecision": "date",
            },
            {
                "bsn": "999970161",
                "firstNames": "Peet",
                "initials": "P.",
                "affixes": "van",
                "lastName": "Paassen",
                "dateOfBirth": "2018-12-01",
                "dateOfBirthPrecision": "date",
            },
            {
                "bsn": "999970185",
                "firstNames": "Pep",
                "initials": "P.",
                "affixes": "van",
                "lastName": "Paassen",
                "dateOfBirth": "2016-05-01",
                "dateOfBirthPrecision": "date",
            },
        ]

        self.assertEqual(
            state.variables["hc_prefill_children_mutable"].value, expected_data
        )
        self.assertEqual(
            state.variables["hc_prefill_children_immutable"].value, expected_data
        )

    def test_children_include_deceased(self):
        submission = SubmissionFactory.from_components(
            auth_info__value="999970124",
            auth_info__attribute=AuthAttribute.bsn,
            components_list=[
                {
                    "key": "hc_prefill_children_mutable",
                    "type": "children",
                    "label": "Children",
                },
            ],
        )
        FormVariableFactory.create(
            key="hc_prefill_children_immutable",
            form=submission.form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "mutable_data_form_variable": "hc_prefill_children_mutable",
                "type": "children",
                "min_age": None,
                "max_age": None,
                "include_deceased": True,
            },
        )

        with time_machine.travel("2025-04-25T18:00:00+01:00", tick=False):
            prefill_variables(submission=submission)

        state = submission.load_submission_value_variables_state()

        expected_data = [
            {
                "bsn": "999970409",
                "firstNames": "Pero",
                "initials": "P.",
                "affixes": "van",
                "lastName": "Paassen",
                "dateOfBirth": "2023-02-01",
                "dateOfBirthPrecision": "date",
            },
            {
                "bsn": "999970161",
                "firstNames": "Peet",
                "initials": "P.",
                "affixes": "van",
                "lastName": "Paassen",
                "dateOfBirth": "2018-12-01",
                "dateOfBirthPrecision": "date",
            },
            {
                "bsn": "999970173",
                "firstNames": "Pelle",
                "initials": "P.",
                "affixes": "van",
                "lastName": "Paassen",
                "dateOfBirth": "2017-09-01",
                "dateOfBirthPrecision": "date",
            },
            {
                "bsn": "999970185",
                "firstNames": "Pep",
                "initials": "P.",
                "affixes": "van",
                "lastName": "Paassen",
                "dateOfBirth": "2016-05-01",
                "dateOfBirthPrecision": "date",
            },
        ]

        self.assertEqual(
            state.variables["hc_prefill_children_mutable"].value, expected_data
        )
        self.assertEqual(
            state.variables["hc_prefill_children_immutable"].value, expected_data
        )

    def test_pre_request_hooks_called(self):
        pre_req_register = Registry()
        mock = MagicMock()

        @pre_req_register("test")
        class PreRequestHook(PreRequestHookBase):
            def __call__(self, *args, **kwargs):
                mock(*args, **kwargs)

        submission = SubmissionFactory.from_components(
            auth_info__value="999970124",
            auth_info__attribute=AuthAttribute.bsn,
            components_list=[
                {
                    "key": "hc_prefill_partners_mutable",
                    "type": "partners",
                    "label": "Partners",
                },
            ],
        )
        FormVariableFactory.create(
            key="hc_prefill_partners_immutable",
            form=submission.form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "type": "partners",
                "mutable_data_form_variable": "hc_prefill_partners_mutable",
            },
        )

        with patch("openforms.pre_requests.clients.registry", new=pre_req_register):
            prefill_variables(submission=submission)

        # 2 API calls expected, 1 for logged in person data, 1 for partner data
        self.assertEqual(mock.call_count, 2)

        # assert that the pre request hooks are called with the
        # expected context to make sure that token exchange works properly
        context = mock.call_args.kwargs["context"]
        self.assertEqual(context, {"submission": submission})


@disable_timelinelog()
class FamilyMembersPrefillPluginStufBgTests(StUFBGAssertionsMixin, TestCase):
    def setUp(self):
        super().setUp()

        self.stuf_bg_service = StufServiceFactory.build()
        stuf_bg_config = StufBGConfig(service=self.stuf_bg_service)
        stuf_bg_config_patcher = patch(
            "stuf.stuf_bg.client.StufBGConfig.get_solo",
            return_value=stuf_bg_config,
        )
        global_config = GlobalConfiguration(
            family_members_data_api=FamilyMembersDataAPIChoices.stuf_bg
        )
        global_config_patcher = patch(
            "openforms.config.models.GlobalConfiguration.get_solo",
            return_value=global_config,
        )

        stuf_bg_config_patcher.start()
        global_config_patcher.start()
        self.addCleanup(stuf_bg_config_patcher.stop)
        self.addCleanup(global_config_patcher.stop)

    def test_partners_prefill_happy_flow(self):
        submission = SubmissionFactory.from_components(
            auth_info__value="111222333",
            auth_info__attribute=AuthAttribute.bsn,
            components_list=[
                {
                    "key": "stuf_bg_partners_mutable",
                    "type": "partners",
                    "label": "Partners",
                },
            ],
        )
        FormVariableFactory.create(
            key="stuf_bg_partners_immutable",
            form=submission.form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "type": "partners",
                "mutable_data_form_variable": "stuf_bg_partners_mutable",
                "min_age": None,
                "max_age": None,
            },
        )

        response_content = self.extract_soap_response(
            "family_members/tests/responses/stuf_bg_one_partner.xml",
            self.stuf_bg_service,
        )

        # validate response
        self.assertSoapBodyIsValid(response_content)

        with requests_mock.Mocker() as m:
            m.post(
                self.stuf_bg_service.get_endpoint(type=EndpointType.vrije_berichten),
                content=response_content,
            )
            prefill_variables(submission=submission)

        request_body = m.last_request.body

        # validate request
        self.assertSoapBodyIsValid(request_body)

        state = submission.variables_state

        expected_data = [
            {
                "bsn": "123123123",
                "firstNames": "Belly",
                "initials": "K",
                "affixes": "van",
                "lastName": "Doe",
                "dateOfBirth": "1985-06-15",
                "deceased": None,
            }
        ]

        self.assertEqual(
            state.variables["stuf_bg_partners_mutable"].value, expected_data
        )
        self.assertEqual(
            state.variables["stuf_bg_partners_immutable"].value, expected_data
        )

    def test_children_prefill_happy_flow(self):
        submission = SubmissionFactory.from_components(
            auth_info__value="111222333",
            auth_info__attribute=AuthAttribute.bsn,
            components_list=[
                {
                    "key": "stuf_bg_prefill_children_mutable",
                    "type": "children",
                    "label": "Children",
                },
            ],
        )
        FormVariableFactory.create(
            key="stuf_bg_prefill_children_immutable",
            form=submission.form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "type": "children",
                "mutable_data_form_variable": "stuf_bg_prefill_children_mutable",
                "min_age": None,
                "max_age": None,
            },
        )

        response_content = self.extract_soap_response(
            "family_members/tests/responses/stuf_bg_children.xml",
            self.stuf_bg_service,
        )

        # validate response
        self.assertSoapBodyIsValid(response_content)

        with requests_mock.Mocker() as m:
            m.post(
                self.stuf_bg_service.get_endpoint(type=EndpointType.vrije_berichten),
                content=response_content,
            )
            prefill_variables(submission=submission)

        request_body = m.last_request.body

        # validate request
        self.assertSoapBodyIsValid(request_body)

        state = submission.variables_state
        expected_data = [
            {
                "bsn": "456789123",
                "firstNames": "Bolly",
                "initials": "K",
                "affixes": "van",
                "lastName": "Doe",
                "dateOfBirth": "1999-06-15",
                "deceased": False,
            },
            {
                "bsn": "789123456",
                "firstNames": "Billy",
                "initials": "K",
                "affixes": "van",
                "lastName": "Doe",
                "dateOfBirth": "1998-07-16",
                "deceased": False,
            },
            {
                "bsn": "123456789",
                "firstNames": "Billy",
                "initials": "K",
                "affixes": "van",
                "lastName": "Doe",
                "dateOfBirth": None,
                "deceased": False,
            },
        ]

        self.assertEqual(
            state.variables["stuf_bg_prefill_children_mutable"].value, expected_data
        )
        self.assertEqual(
            state.variables["stuf_bg_prefill_children_immutable"].value, expected_data
        )

    def test_children_with_exclude_deceased_filter(self):
        submission = SubmissionFactory.from_components(
            auth_info__value="111222333",
            auth_info__attribute=AuthAttribute.bsn,
            components_list=[
                {
                    "key": "stuf_bg_prefill_children_mutable",
                    "type": "children",
                    "label": "Children",
                },
            ],
        )
        FormVariableFactory.create(
            key="stuf_bg_prefill_children_immutable",
            form=submission.form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "type": "children",
                "mutable_data_form_variable": "stuf_bg_prefill_children_mutable",
                "min_age": None,
                "max_age": None,
                "include_deceased": False,
            },
        )

        response_content = self.extract_soap_response(
            "family_members/tests/responses/stuf_bg_children.xml",
            self.stuf_bg_service,
        )

        # validate response
        self.assertSoapBodyIsValid(response_content)

        with requests_mock.Mocker() as m:
            m.post(
                self.stuf_bg_service.get_endpoint(type=EndpointType.vrije_berichten),
                content=response_content,
            )
            prefill_variables(submission=submission)

        request_body = m.last_request.body

        # validate request
        self.assertSoapBodyIsValid(request_body)

        state = submission.variables_state

        expected_data = [
            {
                "bsn": "456789123",
                "firstNames": "Bolly",
                "initials": "K",
                "affixes": "van",
                "lastName": "Doe",
                "dateOfBirth": "1999-06-15",
                "deceased": False,
            },
            {
                "bsn": "789123456",
                "firstNames": "Billy",
                "initials": "K",
                "affixes": "van",
                "lastName": "Doe",
                "dateOfBirth": "1998-07-16",
                "deceased": False,
            },
            # included because no age filter boundaries are provided, so even the
            # children without known DOB are returned
            {
                "bsn": "123456789",
                "firstNames": "Billy",
                "initials": "K",
                "affixes": "van",
                "lastName": "Doe",
                "dateOfBirth": None,
                "deceased": False,
            },
        ]

        self.assertEqual(
            state.variables["stuf_bg_prefill_children_mutable"].value, expected_data
        )
        self.assertEqual(
            state.variables["stuf_bg_prefill_children_immutable"].value, expected_data
        )

    def test_children_with_include_deceased_filter(self):
        submission = SubmissionFactory.from_components(
            auth_info__value="111222333",
            auth_info__attribute=AuthAttribute.bsn,
            components_list=[
                {
                    "key": "stuf_bg_prefill_children_mutable",
                    "type": "children",
                    "label": "Children",
                },
            ],
        )
        FormVariableFactory.create(
            key="stuf_bg_prefill_children_immutable",
            form=submission.form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "type": "children",
                "mutable_data_form_variable": "stuf_bg_prefill_children_mutable",
                "min_age": None,
                "max_age": None,
                "include_deceased": True,
            },
        )

        response_content = self.extract_soap_response(
            "family_members/tests/responses/stuf_bg_children.xml",
            self.stuf_bg_service,
        )

        # validate response
        self.assertSoapBodyIsValid(response_content)

        with requests_mock.Mocker() as m:
            m.post(
                self.stuf_bg_service.get_endpoint(type=EndpointType.vrije_berichten),
                content=response_content,
            )
            prefill_variables(submission=submission)

        request_body = m.last_request.body

        # validate request
        self.assertSoapBodyIsValid(request_body)

        state = submission.load_submission_value_variables_state()

        expected_data = [
            {
                "bsn": "456789123",
                "firstNames": "Bolly",
                "initials": "K",
                "affixes": "van",
                "lastName": "Doe",
                "dateOfBirth": "1999-06-15",
                "deceased": False,
            },
            {
                "bsn": "789123456",
                "firstNames": "Billy",
                "initials": "K",
                "affixes": "van",
                "lastName": "Doe",
                "dateOfBirth": "1998-07-16",
                "deceased": False,
            },
            # included because no age filter boundaries are provided, so even the
            # children without known DOB are returned
            {
                "bsn": "123456789",
                "firstNames": "Billy",
                "initials": "K",
                "affixes": "van",
                "lastName": "Doe",
                "dateOfBirth": None,
                "deceased": False,
            },
            {
                "bsn": "789123543",
                "firstNames": "Other",
                "initials": "K",
                "affixes": "van",
                "lastName": "Doens",
                "dateOfBirth": "1998-07-16",
                "deceased": True,
            },
        ]

        self.assertEqual(
            state.variables["stuf_bg_prefill_children_mutable"].value, expected_data
        )
        self.assertEqual(
            state.variables["stuf_bg_prefill_children_immutable"].value,
            expected_data,
        )

    def test_children_with_incomplete_dateOfBirth_are_shown_when_no_filter(self):
        """
        Children with incomplete data for date of birth.
        All the children should be sent to the frontend when there is no filtering on age
        required.
        """
        submission = SubmissionFactory.from_components(
            auth_info__value="111222333",
            auth_info__attribute=AuthAttribute.bsn,
            components_list=[
                {
                    "key": "stuf_bg_prefill_children_mutable",
                    "type": "children",
                    "label": "Children",
                },
            ],
        )
        FormVariableFactory.create(
            key="stuf_bg_prefill_children_immutable",
            form=submission.form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "type": "children",
                "mutable_data_form_variable": "stuf_bg_prefill_children_mutable",
                "min_age": None,
                "max_age": None,
            },
        )

        response_content = self.extract_soap_response(
            "family_members/tests/responses/stuf_bg_children_incomplete_date_of_birth.xml",
            self.stuf_bg_service,
        )

        # validate response
        self.assertSoapBodyIsValid(response_content)

        with requests_mock.Mocker() as m:
            m.post(
                self.stuf_bg_service.get_endpoint(type=EndpointType.vrije_berichten),
                content=response_content,
            )
            prefill_variables(submission=submission)

        request_body = m.last_request.body

        # validate request
        self.assertSoapBodyIsValid(request_body)

        state = submission.variables_state

        expected_data = [
            {
                "bsn": "456789123",
                "firstNames": "Bolly",
                "initials": "K",
                "affixes": "van",
                "lastName": "Doe",
                "dateOfBirth": "1999-06-15",
                "deceased": False,
            },
            {
                "bsn": "789123456",
                "firstNames": "Billy",
                "initials": "K",
                "affixes": "van",
                "lastName": "Doe",
                "dateOfBirth": "1985",
                "deceased": False,
            },
            {
                "bsn": "123456788",
                "firstNames": "Billy",
                "initials": "K",
                "affixes": "van",
                "lastName": "Doe",
                "dateOfBirth": "198503",
                "deceased": False,
            },
            {
                "bsn": "167556788",
                "firstNames": "Billy",
                "initials": "K",
                "affixes": "van",
                "lastName": "Doe",
                "dateOfBirth": None,
                "deceased": False,
            },
        ]

        self.assertEqual(
            state.variables["stuf_bg_prefill_children_immutable"].value, expected_data
        )

        # Partial dates will be converted to None for the partner component.
        expected_data[1]["dateOfBirth"] = None
        expected_data[2]["dateOfBirth"] = None

        self.assertEqual(
            state.variables["stuf_bg_prefill_children_mutable"].value, expected_data
        )

    def test_children_with_incomplete_dateOfBirth_are_not_shown_when_filter(self):
        """
        Children with incomplete data for date of birth.
        Only the children that have a complete (ISO 8601) date should be filtered and sent
        to the frontend when they need filtering on age.
        """
        submission = SubmissionFactory.from_components(
            auth_info__value="111222333",
            auth_info__attribute=AuthAttribute.bsn,
            components_list=[
                {
                    "key": "stuf_bg_prefill_children_mutable",
                    "type": "children",
                    "label": "Children",
                },
            ],
        )
        FormVariableFactory.create(
            key="stuf_bg_prefill_children_immutable",
            form=submission.form,
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            prefill_plugin=PLUGIN_IDENTIFIER,
            prefill_options={
                "type": "children",
                "mutable_data_form_variable": "stuf_bg_prefill_children_mutable",
                "min_age": 18,
                "max_age": 30,
            },
        )

        response_content = self.extract_soap_response(
            "family_members/tests/responses/stuf_bg_children_incomplete_date_of_birth.xml",
            self.stuf_bg_service,
        )

        # validate response
        self.assertSoapBodyIsValid(response_content)

        with requests_mock.Mocker() as m:
            m.post(
                self.stuf_bg_service.get_endpoint(type=EndpointType.vrije_berichten),
                content=response_content,
            )
            prefill_variables(submission=submission)

        request_body = m.last_request.body

        # validate request
        self.assertSoapBodyIsValid(request_body)

        state = submission.variables_state

        expected_data = [
            {
                "bsn": "456789123",
                "firstNames": "Bolly",
                "initials": "K",
                "affixes": "van",
                "lastName": "Doe",
                "dateOfBirth": "1999-06-15",
                "deceased": False,
            },
        ]

        self.assertEqual(
            state.variables["stuf_bg_prefill_children_mutable"].value, expected_data
        )
        self.assertEqual(
            state.variables["stuf_bg_prefill_children_immutable"].value, expected_data
        )


class FamilyMembersVendorHintTests(SimpleTestCase):
    def _get_options(self, plugin: FamilyMembersPrefill):
        serializer = plugin.options(
            data={
                "type": FamilyMembersTypeChoices.partners,
                "mutable_data_form_variable": "partners",
            }
        )
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    @patch("openforms.config.models.GlobalConfiguration.get_solo")
    @patch("openforms.contrib.haal_centraal.models.HaalCentraalConfig.get_solo")
    def test_get_vendor_hint_haal_centraal(self, get_hc_solo, get_global_solo):
        plugin = FamilyMembersPrefill(PLUGIN_IDENTIFIER)
        options = self._get_options(plugin)
        get_global_solo.return_value = GlobalConfiguration(
            family_members_data_api=FamilyMembersDataAPIChoices.haal_centraal
        )

        with self.subTest("with service configured"):
            get_hc_solo.return_value = HaalCentraalConfig(
                brp_personen_service=ServiceFactory.build(
                    api_root="https://brp.example/api/"
                )
            )
            self.assertEqual(
                list(plugin.get_vendor_hints(options)), ["https://brp.example/api/"]
            )

        with self.subTest("without service configured"):
            get_hc_solo.return_value = HaalCentraalConfig(brp_personen_service=None)
            self.assertEqual(list(plugin.get_vendor_hints(options)), [])

    @patch("openforms.config.models.GlobalConfiguration.get_solo")
    @patch("stuf.stuf_bg.models.StufBGConfig.get_solo")
    def test_get_vendor_hint_stuf_bg(self, get_stuf_solo, get_global_solo):
        plugin = FamilyMembersPrefill(PLUGIN_IDENTIFIER)
        options = self._get_options(plugin)
        get_global_solo.return_value = GlobalConfiguration(
            family_members_data_api=FamilyMembersDataAPIChoices.stuf_bg
        )

        with self.subTest("with service configured"):
            get_stuf_solo.return_value = StufBGConfig(
                service=StufServiceFactory.build(
                    soap_service__url="https://soap.example/bg"
                )
            )
            self.assertEqual(
                list(plugin.get_vendor_hints(options)), ["https://soap.example/bg"]
            )

        with self.subTest("without service configured"):
            get_stuf_solo.return_value = StufBGConfig(service=None)
            self.assertEqual(list(plugin.get_vendor_hints(options)), [])
