import datetime
import json
from base64 import b64decode
from uuid import uuid4

from django.core.exceptions import SuspiciousOperation
from django.test import SimpleTestCase, TestCase, tag

import requests_mock
import time_machine
from privates.test import temp_private_root
from requests import RequestException
from zgw_consumers.constants import AuthTypes
from zgw_consumers.test.factories import ServiceFactory

from openforms.formio.constants import DataSrcOptions
from openforms.forms.tests.factories import FormVersionFactory
from openforms.submissions.tests.factories import (
    FormVariableFactory,
    SubmissionFactory,
    SubmissionFileAttachmentFactory,
    SubmissionValueVariableFactory,
)
from openforms.utils.tests.cache import clear_caches
from openforms.utils.tests.vcr import OFVCRMixin
from openforms.variables.constants import FormVariableDataTypes

from ..plugin import GenericJSONRegistration
from ..typing import GenericJSONOptions


@temp_private_root()
class GenericJSONBackendTests(OFVCRMixin, TestCase):
    maxDiff = None

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.json_dump_service = ServiceFactory.create(
            api_root="http://localhost:80/", auth_type=AuthTypes.no_auth
        )
        cls.referencelists_service = ServiceFactory.create(
            api_root="http://localhost:8004/api/v1/",
            slug="referentielijsten",
            auth_type=AuthTypes.no_auth,
        )

    def setUp(self):
        super().setUp()
        self.addCleanup(clear_caches)

    def test_submission_happy_flow(self):
        submission = SubmissionFactory.from_components(
            [
                {"key": "firstName", "type": "textfield"},
                {"key": "lastName", "type": "textfield"},
                {
                    "key": "file",
                    "type": "file",
                    "validate": {"maxLength": 1},
                    "file": {"type": []},
                    "url": "",
                },
            ],
            completed=True,
            submitted_data={
                "firstName": "We Are",
                "lastName": "Checking",
                "file": [
                    {
                        "url": "some://url",
                        "name": "my-foo.bin",
                        "type": "application/foo",
                        "originalName": "my-foo.bin",
                    }
                ],
            },
            bsn="123456789",
            with_public_registration_reference=True,
        )

        SubmissionFileAttachmentFactory.create(
            submission_variable__key="file",
            submission_step=submission.steps[0],
            file_name="test_file.txt",
            original_name="test_file.txt",
            content_type="application/text",
            content__data=b"This is example content.",
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["auth_bsn", "firstName", "file"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        expected_values = {
            # Note that `lastName` is not included here as it wasn't specified in the variables
            "auth_bsn": "123456789",
            "firstName": "We Are",
            "file": {
                "file_name": "test_file.txt",
                "content": "VGhpcyBpcyBleGFtcGxlIGNvbnRlbnQu",
            },
        }
        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object",
            "properties": {
                "auth_bsn": {
                    "title": "BSN",
                    "description": (
                        "Uniquely identifies the authenticated person. This "
                        "value follows the rules for Dutch social security "
                        "numbers."
                    ),
                    "type": "string",
                    "pattern": "^\\d{9}$|^$",
                    "format": "nl-bsn",
                },
                "firstName": {"title": "Firstname", "type": "string"},
                "file": {
                    "title": "File",
                    "type": "object",
                    "properties": {
                        "file_name": {"type": "string"},
                        "content": {"type": "string", "format": "base64"},
                    },
                    "required": ["file_name", "content"],
                    "additionalProperties": False,
                },
            },
            "required": ["auth_bsn", "firstName", "file"],
            "additionalProperties": False,
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

        with self.subTest("attachment content encoded"):
            decoded_content = b64decode(
                result["api_response"]["data"]["values"]["file"]["content"]
            )
            self.assertEqual(decoded_content, b"This is example content.")

    def test_exception_raised_when_service_returns_unexpected_status_code(self):
        submission = SubmissionFactory.from_components(
            [
                {"key": "firstName", "type": "textfield"},
                {"key": "lastName", "type": "textfield"},
            ],
            completed=True,
            submitted_data={"firstName": "We Are", "lastName": "Checking"},
            bsn="123456789",
            with_public_registration_reference=True,
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "fake_endpoint",
            "variables": ["firstName", "auth_bsn"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        with self.assertRaises(RequestException):
            json_plugin.register_submission(submission, options)

    def test_multiple_file_uploads(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "file",
                    "type": "file",
                    "validate": {"maxLength": None},
                    "file": {"type": []},
                    "url": "",
                }
            ],
            completed=True,
            submitted_data={
                "file": [
                    {
                        "url": "some://url",
                        "name": "file1.txt",
                        "type": "application/text",
                        "originalName": "file1.txt",
                    },
                    {
                        "url": "some://url",
                        "name": "file2.txt",
                        "type": "application/text",
                        "originalName": "file2.txt",
                    },
                ],
            },
            with_public_registration_reference=True,
        )

        SubmissionFileAttachmentFactory.create(
            submission_variable__key="file",
            submission_step=submission.steps[0],
            file_name="file1.txt",
            original_name="file1.txt",
            content_type="application/text",
            content__data=b"This is example content.",
        )

        SubmissionFileAttachmentFactory.create(
            submission_variable__key="file",
            submission_step=submission.steps[0],
            file_name="file2.txt",
            original_name="file2.txt",
            content_type="application/text",
            content__data=b"Content example is this.",
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["file"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        expected_values = {
            "file": [
                {
                    "file_name": "file1.txt",
                    "content": "VGhpcyBpcyBleGFtcGxlIGNvbnRlbnQu",  # This is example content.
                },
                {
                    "file_name": "file2.txt",
                    "content": "Q29udGVudCBleGFtcGxlIGlzIHRoaXMu",  # Content example is this.
                },
            ],
        }
        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object",
            "properties": {
                "file": {
                    "title": "File",
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "file_name": {"type": "string"},
                            "content": {"type": "string", "format": "base64"},
                        },
                        "required": ["file_name", "content"],
                        "additionalProperties": False,
                    },
                }
            },
            "additionalProperties": False,
            "required": ["file"],
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

    def test_one_file_upload_for_multiple_files_component(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "file",
                    "type": "file",
                    "validate": {"maxLength": None},
                    "file": {"type": []},
                    "url": "",
                }
            ],
            completed=True,
            submitted_data={
                "file": [
                    {
                        "url": "some://url",
                        "name": "file1.txt",
                        "type": "application/text",
                        "originalName": "file1.txt",
                    }
                ],
            },
            with_public_registration_reference=True,
        )

        SubmissionFileAttachmentFactory.create(
            submission_variable__key="file",
            submission_step=submission.steps[0],
            file_name="file1.txt",
            original_name="file1.txt",
            content_type="application/text",
            content__data=b"This is example content.",
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["file"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        expected_values = {
            "file": [
                {
                    "file_name": "file1.txt",
                    "content": "VGhpcyBpcyBleGFtcGxlIGNvbnRlbnQu",  # This is example content.
                },
            ],
        }
        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object",
            "properties": {
                "file": {
                    "title": "File",
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "file_name": {"type": "string"},
                            "content": {"type": "string", "format": "base64"},
                        },
                        "required": ["file_name", "content"],
                        "additionalProperties": False,
                    },
                }
            },
            "additionalProperties": False,
            "required": ["file"],
        }

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

    def test_no_file_upload_for_single_file_component(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "file",
                    "type": "file",
                    "validate": {"maxLength": 1},
                    "file": {"type": []},
                    "url": "",
                }
            ],
            completed=True,
            submitted_data={
                "file": [],
            },
            with_public_registration_reference=True,
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["file"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        expected_values = {"file": None}
        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object",
            "properties": {
                "file": {
                    "title": "File",
                    "type": "null",
                },
            },
            "additionalProperties": False,
            "required": ["file"],
        }

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

    def test_no_file_upload_for_multiple_files_component(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "file",
                    "type": "file",
                    "validate": {"maxLength": None},
                    "file": {"type": []},
                    "url": "",
                }
            ],
            completed=True,
            submitted_data={
                "file": [],
            },
            with_public_registration_reference=True,
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["file"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        expected_values = {"file": []}
        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object",
            "properties": {
                "file": {
                    "title": "File",
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "file_name": {"type": "string"},
                            "content": {"type": "string", "format": "base64"},
                        },
                        "required": ["file_name", "content"],
                        "additionalProperties": False,
                    },
                }
            },
            "required": ["file"],
            "additionalProperties": False,
        }

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

    def test_path_traversal_attack(self):
        submission = SubmissionFactory.from_components(
            [
                {"key": "firstName", "type": "textfield"},
                {"key": "lastName", "type": "textfield"},
            ],
            completed=True,
            submitted_data={
                "firstName": "We Are",
                "lastName": "Checking",
            },
            bsn="123456789",
            with_public_registration_reference=True,
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "..",
            "variables": ["firstName", "file", "auth_bsn"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        for path in ("..", "../foo", "foo/..", "foo/../bar"):
            with self.subTest(path), self.assertRaises(SuspiciousOperation):
                options["path"] = path
                json_plugin.register_submission(submission, options)

    def test_list_transformation_in_selectboxes_with_manual_src(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "selectBoxes1",
                    "type": "selectboxes",
                    "openForms": {"dataSrc": DataSrcOptions.manual},
                    "values": [
                        {"label": "manual 1", "value": "manual1"},
                        {"label": "manual 2", "value": "manual2"},
                    ],
                },
                {
                    "key": "selectBoxes2",
                    "type": "selectboxes",
                    "openForms": {"dataSrc": "manual"},
                    "values": [
                        {"label": "manual array 1", "value": "manualarray1"},
                        {"label": "manual array 2", "value": "manualarray2"},
                    ],
                },
            ],
            completed=True,
            submitted_data={
                "selectBoxes1": {"manual1": True, "manual2": False},
                "selectBoxes2": {"manualarray1": False, "manualarray2": True},
            },
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["selectBoxes1", "selectBoxes2"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": ["selectBoxes2"],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        expected_values = {
            "selectBoxes1": {"manual1": True, "manual2": False},
            "selectBoxes2": ["manualarray2"],
        }
        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "additionalProperties": False,
            "properties": {
                "selectBoxes1": {
                    "additionalProperties": False,
                    "properties": {
                        "manual1": {"type": "boolean"},
                        "manual2": {"type": "boolean"},
                    },
                    "required": ["manual1", "manual2"],
                    "title": "Selectboxes1",
                    "type": "object",
                },
                "selectBoxes2": {
                    "items": {
                        "enum": ["manualarray1", "manualarray2"],
                        "type": "string",
                    },
                    "title": "Selectboxes2",
                    "type": "array",
                },
            },
            "required": ["selectBoxes1", "selectBoxes2"],
            "type": "object",
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

    def test_list_transformation_in_selectboxes_with_form_variable_src(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "selectBoxes1",
                    "type": "selectboxes",
                    "openForms": {
                        "dataSrc": DataSrcOptions.variable,
                        "itemsExpression": {"var": "valuesForSelect"},
                    },
                    "data": {
                        "values": [],
                        "json": "",
                        "url": "",
                        "resource": "",
                        "custom": "",
                    },
                },
                {
                    "key": "selectBoxes2",
                    "type": "selectboxes",
                    "openForms": {
                        "dataSrc": DataSrcOptions.variable,
                        "itemsExpression": {"var": "valuesForSelect"},
                    },
                    "data": {
                        "values": [],
                        "json": "",
                        "url": "",
                        "resource": "",
                        "custom": "",
                    },
                },
            ],
            completed=True,
            submitted_data={
                "selectBoxes1": {"A": True, "B": False},
                "selectBoxes2": {"A": False, "B": True},
            },
        )

        FormVariableFactory.create(
            form=submission.form,
            name="Values for select",
            key="valuesForSelect",
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            initial_value=["A", "B"],
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["selectBoxes1", "selectBoxes2"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": ["selectBoxes2"],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        expected_values = {
            "selectBoxes1": {"A": True, "B": False},
            "selectBoxes2": ["B"],
        }
        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "additionalProperties": False,
            "properties": {
                "selectBoxes1": {
                    "additionalProperties": False,
                    "properties": {
                        "A": {"type": "boolean"},
                        "B": {"type": "boolean"},
                    },
                    "required": ["A", "B"],
                    "title": "Selectboxes1",
                    "type": "object",
                },
                "selectBoxes2": {
                    "items": {"enum": ["A", "B"], "type": "string"},
                    "title": "Selectboxes2",
                    "type": "array",
                },
            },
            "required": ["selectBoxes1", "selectBoxes2"],
            "type": "object",
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

    def test_list_transformation_in_selectboxes_with_referencelists_src(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "selectBoxes1",
                    "type": "selectboxes",
                    "openForms": {
                        "code": "tabel1",
                        "dataSrc": DataSrcOptions.reference_lists,
                        "service": "referentielijsten",
                    },
                },
                {
                    "key": "selectBoxes2",
                    "type": "selectboxes",
                    "openForms": {
                        "code": "tabel1",
                        "dataSrc": DataSrcOptions.reference_lists,
                        "service": "referentielijsten",
                    },
                },
            ],
            completed=True,
            submitted_data={
                "selectBoxes1": {"option1": True, "option2": False},
                "selectBoxes2": {"option1": False, "option2": True},
            },
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["selectBoxes1", "selectBoxes2"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": ["selectBoxes2"],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        expected_values = {
            "selectBoxes1": {"option1": True, "option2": False},
            "selectBoxes2": ["option2"],
        }
        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "additionalProperties": False,
            "properties": {
                "selectBoxes1": {
                    "additionalProperties": False,
                    "properties": {
                        "option1": {"type": "boolean"},
                        "option2": {"type": "boolean"},
                    },
                    "required": ["option2", "option1"],
                    "title": "Selectboxes1",
                    "type": "object",
                },
                "selectBoxes2": {
                    "items": {"enum": ["option2", "option1"], "type": "string"},
                    "title": "Selectboxes2",
                    "type": "array",
                },
            },
            "required": ["selectBoxes1", "selectBoxes2"],
            "type": "object",
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

    def test_select_component_with_manual_data_source(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "label": "Select",
                    "key": "select",
                    "type": "select",
                    "multiple": True,
                    "data": {
                        "values": [
                            {"value": "a", "label": "A"},
                            {"value": "b", "label": "B"},
                            {"value": "c", "label": "C"},
                        ],
                        "json": "",
                        "url": "",
                        "resource": "",
                        "custom": "",
                    },
                    "defaultValue": [],
                },
            ],
            completed=True,
            submitted_data={"select": ["a", "c"]},
            with_public_registration_reference=True,
        )

        json_plugin = GenericJSONRegistration("json_registration_plugin")

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["select"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        self.assertEqual(
            result["api_response"]["data"]["values_schema"]["properties"]["select"][
                "items"
            ]["enum"],
            ["a", "b", "c", ""],
        )

    def test_select_component_with_form_variable_as_data_source(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "label": "Select",
                    "key": "select",
                    "type": "select",
                    "multiple": True,
                    "openForms": {
                        "dataSrc": DataSrcOptions.variable,
                        "itemsExpression": {"var": "valuesForSelect"},
                    },
                    "data": {
                        "values": [],
                        "json": "",
                        "url": "",
                        "resource": "",
                        "custom": "",
                    },
                    "defaultValue": [],
                },
            ],
            completed=True,
            submitted_data={"select": ["A", "C"]},
            with_public_registration_reference=True,
        )

        FormVariableFactory.create(
            form=submission.form,
            name="Values for select",
            key="valuesForSelect",
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            initial_value=["A", "B", "C"],
        )

        json_plugin = GenericJSONRegistration("json_registration_plugin")

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["select"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        self.assertEqual(
            result["api_response"]["data"]["values_schema"]["properties"]["select"][
                "items"
            ]["enum"],
            ["A", "B", "C", ""],
        )

    def test_select_component_with_referencelists_as_data_source(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "label": "Select",
                    "key": "select",
                    "type": "select",
                    "multiple": True,
                    "openForms": {
                        "code": "tabel1",
                        "dataSrc": DataSrcOptions.reference_lists,
                        "service": "referentielijsten",
                    },
                    "data": {
                        "values": [],
                        "json": "",
                        "url": "",
                        "resource": "",
                        "custom": "",
                    },
                    "defaultValue": [],
                },
            ],
            completed=True,
            submitted_data={"select": ["option1"]},
            with_public_registration_reference=True,
        )

        json_plugin = GenericJSONRegistration("json_registration_plugin")

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["select"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        self.assertEqual(
            result["api_response"]["data"]["values_schema"]["properties"]["select"][
                "items"
            ]["enum"],
            ["option2", "option1", ""],
        )

    def test_select_boxes_component_with_form_variable_as_data_source(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "label": "Select Boxes",
                    "key": "selectBoxes",
                    "type": "selectboxes",
                    "openForms": {
                        "dataSrc": DataSrcOptions.variable,
                        "translations": {},
                        "itemsExpression": {"var": "valuesForSelectBoxes"},
                    },
                    "values": [],
                },
            ],
            completed=True,
            submitted_data={"selectBoxes": {"A": True, "B": False, "C": True}},
            with_public_registration_reference=True,
        )

        FormVariableFactory.create(
            form=submission.form,
            name="Values for select boxes",
            key="valuesForSelectBoxes",
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            initial_value=["A", "B", "C"],
        )

        json_plugin = GenericJSONRegistration("json_registration_plugin")

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["selectBoxes"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        expected_schema = {
            "title": "Select Boxes",
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "A": {"type": "boolean"},
                "B": {"type": "boolean"},
                "C": {"type": "boolean"},
            },
            "required": ["A", "B", "C"],
        }

        self.assertEqual(
            result["api_response"]["data"]["values_schema"]["properties"][
                "selectBoxes"
            ],
            expected_schema,
        )

    def test_radio_component_with_manual_data_source(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "label": "Radio",
                    "key": "radio",
                    "type": "radio",
                    "values": [
                        {"label": "A", "value": "a"},
                        {"label": "B", "value": "b"},
                        {"label": "C", "value": "c"},
                    ],
                },
            ],
            completed=True,
            submitted_data={"radio": "b"},
        )

        json_plugin = GenericJSONRegistration("json_registration_plugin")

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["radio"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        self.assertEqual(
            result["api_response"]["data"]["values_schema"]["properties"]["radio"][
                "enum"
            ],
            ["a", "b", "c", ""],
        )

    def test_radio_component_with_form_variable_as_data_source(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "label": "Radio",
                    "key": "radio",
                    "type": "radio",
                    "openForms": {
                        "dataSrc": DataSrcOptions.variable,
                        "translations": {},
                        "itemsExpression": {"var": "valuesForRadio"},
                    },
                    "values": [],
                },
            ],
            completed=True,
            submitted_data={"radio": "A"},
            with_public_registration_reference=True,
        )

        FormVariableFactory.create(
            form=submission.form,
            name="Values for radio",
            key="valuesForRadio",
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            initial_value=["A", "B", "C"],
        )

        json_plugin = GenericJSONRegistration("json_registration_plugin")

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["radio"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        self.assertEqual(
            result["api_response"]["data"]["values_schema"]["properties"]["radio"][
                "enum"
            ],
            ["A", "B", "C", ""],
        )

    def test_radio_component_with_referencelists_data_source(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "label": "Radio",
                    "key": "radio",
                    "type": "radio",
                    "openForms": {
                        "code": "tabel1",
                        "dataSrc": DataSrcOptions.reference_lists,
                        "service": "referentielijsten",
                    },
                },
            ],
            completed=True,
            submitted_data={"radio": "option1"},
        )

        json_plugin = GenericJSONRegistration("json_registration_plugin")

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["radio"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        self.assertEqual(
            result["api_response"]["data"]["values_schema"]["properties"]["radio"][
                "enum"
            ],
            ["option2", "option1", ""],
        )

    def test_components_with_form_variable_as_data_source_in_edit_grid_component(
        self,
    ):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "repeatingGroup",
                    "label": "Repeating Group",
                    "type": "editgrid",
                    "groupLabel": "item",
                    "components": [
                        {
                            "label": "Radio",
                            "key": "radio",
                            "type": "radio",
                            "openForms": {
                                "dataSrc": "variable",
                                "translations": {},
                                "itemsExpression": {"var": "valuesForComponent"},
                            },
                            "values": [],
                        },
                        {
                            "label": "Select",
                            "key": "select",
                            "type": "select",
                            "multiple": False,
                            "openForms": {
                                "dataSrc": "variable",
                                "itemsExpression": {"var": "valuesForComponent"},
                            },
                            "data": {
                                "values": [],
                                "json": "",
                                "url": "",
                                "resource": "",
                                "custom": "",
                            },
                        },
                        {
                            "label": "Select Boxes",
                            "key": "selectBoxes",
                            "type": "selectboxes",
                            "openForms": {
                                "dataSrc": "variable",
                                "translations": {},
                                "itemsExpression": {"var": "valuesForComponent"},
                            },
                            "values": [],
                        },
                    ],
                }
            ],
            completed=True,
            submitted_data={
                "repeatingGroup": [
                    {
                        "radio": "A",
                        "select": "B",
                        "selectBoxes": {"A": False, "B": False, "C": True},
                    }
                ]
            },
            with_public_registration_reference=True,
        )

        FormVariableFactory.create(
            form=submission.form,
            name="Values for components",
            key="valuesForComponent",
            user_defined=True,
            data_type=FormVariableDataTypes.array,
            initial_value=["A", "B", "C"],
        )

        json_plugin = GenericJSONRegistration("json_registration_plugin")

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["repeatingGroup"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        with self.subTest("radio"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"]["properties"][
                    "repeatingGroup"
                ]["items"]["properties"]["radio"]["enum"],
                ["A", "B", "C", ""],
            )

        with self.subTest("select"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"]["properties"][
                    "repeatingGroup"
                ]["items"]["properties"]["select"]["enum"],
                ["A", "B", "C", ""],
            )

        with self.subTest("selectBoxes"):
            self.assertEqual(
                list(
                    result["api_response"]["data"]["values_schema"]["properties"][
                        "repeatingGroup"
                    ]["items"]["properties"]["selectBoxes"]["properties"].keys()
                ),
                ["A", "B", "C"],
            )

    @tag("gh-5041")
    def test_nested_component_key(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "nested.text",
                    "type": "textfield",
                    "label": "Nested text field",
                },
                {
                    "key": "nested.file",
                    "label": "Nested file",
                    "type": "file",
                    "validate": {"maxLength": 1},
                    "file": {"type": []},
                    "url": "",
                },
                {
                    "key": "editgrid",
                    "label": "Edit grid",
                    "type": "editgrid",
                    "groupLabel": "item",
                    "components": [
                        {
                            "key": "nested.file2",
                            "label": "File upload",
                            "type": "file",
                            "validate": {"maxLength": 1},
                            "file": {"type": []},
                            "url": "",
                        },
                    ],
                },
            ],
            completed=True,
            submitted_data={
                "nested": {
                    "text": "foo",
                    "file": [
                        {
                            "url": "some://url",
                            "name": "file1.txt",
                            "type": "application/text",
                            "originalName": "file1.txt",
                        }
                    ],
                },
                "editgrid": [
                    {
                        "nested": {
                            "file2": [
                                {
                                    "url": "some://url",
                                    "name": "file2.txt",
                                    "type": "application/text",
                                    "originalName": "file2.txt",
                                }
                            ]
                        }
                    }
                ],
            },
            with_public_registration_reference=True,
        )

        SubmissionFileAttachmentFactory.create(
            submission_variable__key="nested.file",
            submission_step=submission.steps[0],
            file_name="file1.txt",
            original_name="file1.txt",
            content_type="application/text",
            content__data=b"This is example content.",
        )

        SubmissionFileAttachmentFactory.create(
            submission_variable__key="editgrid",
            submission_variable__form_variable__data_subtype=FormVariableDataTypes.editgrid,
            submission_step=submission.steps[0],
            file_name="file2.txt",
            original_name="file2.txt",
            content_type="application/text",
            content__data=b"This is example content.",
            component_key="nested.file2",
            _data_path="editgrid.0.nested.file2",
        )

        json_plugin = GenericJSONRegistration("json_registration_plugin")

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["nested.text", "nested.file", "editgrid"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        expected_values = {
            "nested": {
                "text": "foo",
                "file": {
                    "content": "VGhpcyBpcyBleGFtcGxlIGNvbnRlbnQu",
                    "file_name": "file1.txt",
                },
            },
            "editgrid": [
                {
                    "nested": {
                        "file2": {
                            "content": "VGhpcyBpcyBleGFtcGxlIGNvbnRlbnQu",
                            "file_name": "file2.txt",
                        }
                    }
                },
            ],
        }
        expected_properties = {
            "editgrid": {
                "items": {
                    "type": "object",
                    "properties": {
                        "nested": {
                            "type": "object",
                            "properties": {
                                "file2": {
                                    "title": "File upload",
                                    "type": "object",
                                    "properties": {
                                        "content": {
                                            "format": "base64",
                                            "type": "string",
                                        },
                                        "file_name": {"type": "string"},
                                    },
                                    "required": ["file_name", "content"],
                                    "additionalProperties": False,
                                }
                            },
                            "required": ["file2"],
                            "additionalProperties": False,
                        }
                    },
                    "required": ["nested"],
                    "additionalProperties": False,
                },
                "title": "Edit grid",
                "type": "array",
            },
            "nested": {
                "type": "object",
                "properties": {
                    "file": {
                        "title": "Nested file",
                        "type": "object",
                        "properties": {
                            "content": {"format": "base64", "type": "string"},
                            "file_name": {"type": "string"},
                        },
                        "required": ["file_name", "content"],
                        "additionalProperties": False,
                    },
                    "text": {"title": "Nested text field", "type": "string"},
                },
                "required": ["text", "file"],
                "additionalProperties": False,
            },
        }

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema_properties"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"]["properties"],
                expected_properties,
            )

    @time_machine.travel("2025-01-30T13:05:00Z", tick=False)
    def test_metadata(self):
        submission = SubmissionFactory.from_components(
            [
                {"key": "firstName", "type": "textfield"},
                {"key": "lastName", "type": "textfield"},
            ],
            completed=True,
            submitted_data={
                "firstName": "We Are",
                "lastName": "Checking",
            },
            bsn="123456789",
            public_registration_reference="OF-ABC123",
        )
        FormVersionFactory.create(form=submission.form, description="Version 1.0")

        json_plugin = GenericJSONRegistration("json_registration_plugin")
        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": [],
            "fixed_metadata_variables": [
                "public_reference",
                "form_version",
                "registration_timestamp",
            ],
            "additional_metadata_variables": ["auth_type"],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        result = json_plugin.register_submission(submission, options)
        assert result is not None

        expected_metadata = {
            "auth_type": "bsn",
            "form_version": "Version 1.0",
            "public_reference": "OF-ABC123",
            "registration_timestamp": "2025-01-30T13:05:00Z",
        }
        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "additionalProperties": False,
            "properties": {
                "auth_type": {
                    "enum": [
                        "bsn",
                        "kvk",
                        "pseudo",
                        "employee_id",
                        "local_user_id",
                        "",
                    ],
                    "title": "Authentication type",
                    "type": "string",
                },
                "form_version": {"title": "Form version", "type": "string"},
                "public_reference": {"title": "Public reference", "type": "string"},
                "registration_timestamp": {
                    "format": "date-time",
                    "title": "Registration timestamp",
                    "type": "string",
                },
            },
            "required": [
                "auth_type",
                "public_reference",
                "form_version",
                "registration_timestamp",
            ],
            "type": "object",
        }

        with self.subTest("metadata"):
            self.assertEqual(
                result["api_response"]["data"]["metadata"], expected_metadata
            )

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["metadata_schema"], expected_schema
            )

    def test_file_in_edit_grid_component(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "repeatingGroup",
                    "label": "Repeating Group",
                    "type": "editgrid",
                    "groupLabel": "item",
                    "components": [
                        {
                            "key": "fileUploadInRepeating",
                            "label": "File upload",
                            "type": "file",
                            "validate": {"maxLength": None},
                            "file": {"type": []},
                            "url": "",
                        },
                    ],
                }
            ],
            completed=True,
            submitted_data={
                "repeatingGroup": [
                    {
                        "fileUploadInRepeating": [
                            {
                                "url": "http://example.com/api/v2/submissions/files/1",
                                "data": {
                                    "url": "https://example.com/api/v2/submissions/files/1",
                                    "form": "",
                                    "name": "test_file.txt",
                                    "size": 29,
                                    "baseUrl": "http://example.com/api/v2/",
                                    "project": "",
                                },
                                "name": "test_file.txt",
                                "size": 29,
                                "type": "text/plain",
                                "storage": "url",
                                "originalName": "test_file.txt",
                            },
                            {
                                "url": "https://example.com/api/v2/submissions/files/2",
                                "data": {
                                    "url": "https://example.com/api/v2/submissions/files/2",
                                    "form": "",
                                    "name": "test_file_2.txt",
                                    "size": 29,
                                    "baseUrl": "http://example.com/api/v2/",
                                    "project": "",
                                },
                                "name": "test_file_2.txt",
                                "size": 29,
                                "type": "text/plain",
                                "storage": "url",
                                "originalName": "test_file_2.txt",
                            },
                        ],
                    },
                    {
                        "fileUploadInRepeating": [
                            {
                                "url": "https://example.com/api/v2/submissions/files/3",
                                "data": {
                                    "url": "https://example.com/api/v2/submissions/files/3",
                                    "form": "",
                                    "name": "test_file_3.txt",
                                    "size": 29,
                                    "baseUrl": "http://example.com/api/v2/",
                                    "project": "",
                                },
                                "name": "test_file_3.txt",
                                "size": 29,
                                "type": "text/plain",
                                "storage": "url",
                                "originalName": "test_file_3.txt",
                            }
                        ],
                    },
                ]
            },
            bsn="123456789",
            with_public_registration_reference=True,
        )

        SubmissionFileAttachmentFactory.create(
            submission_variable__key="repeatingGroup",
            submission_variable__form_variable__data_subtype=FormVariableDataTypes.editgrid,
            submission_step=submission.steps[0],
            file_name="test_file.txt",
            original_name="test_file.txt",
            content_type="application/text",
            content__data=b"This is example content.",
            component_key="fileUploadInRepeating",
            _data_path="repeatingGroup.0.fileUploadInRepeating",
        )

        SubmissionFileAttachmentFactory.create(
            submission_variable__key="repeatingGroup",
            submission_variable__form_variable__data_subtype=FormVariableDataTypes.editgrid,
            submission_step=submission.steps[0],
            file_name="test_file_2.txt",
            original_name="test_file_2.txt",
            content_type="application/text",
            content__data=b"This is example content 2.",
            component_key="fileUploadInRepeating",
            _data_path="repeatingGroup.0.fileUploadInRepeating",
        )

        SubmissionFileAttachmentFactory.create(
            submission_variable__key="repeatingGroup",
            submission_variable__form_variable__data_subtype=FormVariableDataTypes.editgrid,
            submission_step=submission.steps[0],
            file_name="test_file_3.txt",
            original_name="test_file_3.txt",
            content_type="application/text",
            content__data=b"This is example content 3.",
            component_key="fileUploadInRepeating",
            _data_path="repeatingGroup.1.fileUploadInRepeating",
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["repeatingGroup"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        expected_values = {
            "repeatingGroup": [
                {
                    "fileUploadInRepeating": [
                        {
                            "content": "VGhpcyBpcyBleGFtcGxlIGNvbnRlbnQu",
                            "file_name": "test_file.txt",
                        },
                        {
                            "content": "VGhpcyBpcyBleGFtcGxlIGNvbnRlbnQgMi4=",
                            "file_name": "test_file_2.txt",
                        },
                    ]
                },
                {
                    "fileUploadInRepeating": [
                        {
                            "content": "VGhpcyBpcyBleGFtcGxlIGNvbnRlbnQgMy4=",
                            "file_name": "test_file_3.txt",
                        },
                    ]
                },
            ]
        }
        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "additionalProperties": False,
            "properties": {
                "repeatingGroup": {
                    "items": {
                        "additionalProperties": False,
                        "properties": {
                            "fileUploadInRepeating": {
                                "items": {
                                    "additionalProperties": False,
                                    "properties": {
                                        "content": {
                                            "format": "base64",
                                            "type": "string",
                                        },
                                        "file_name": {"type": "string"},
                                    },
                                    "required": ["file_name", "content"],
                                    "type": "object",
                                },
                                "title": "File upload",
                                "type": "array",
                            }
                        },
                        "required": ["fileUploadInRepeating"],
                        "type": "object",
                    },
                    "title": "Repeating Group",
                    "type": "array",
                }
            },
            "required": ["repeatingGroup"],
            "type": "object",
        }

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

    @tag("gh-5205")
    def test_hidden_field_not_in_schema(self):
        submission = SubmissionFactory.from_components(
            [
                {"key": "firstName", "type": "textfield"},
                {"key": "lastName", "type": "textfield", "hidden": True},
            ],
            completed=True,
            submitted_data={"firstName": "Oscar"},
            bsn="123456789",
            with_public_registration_reference=True,
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["firstName", "lastName"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        expected_values = {"firstName": "Oscar"}
        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object",
            "properties": {
                "firstName": {"title": "Firstname", "type": "string"},
            },
            "required": ["firstName"],
            "additionalProperties": False,
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

    def test_partners_components_schema(self):
        submission = SubmissionFactory.from_components(
            [{"key": "partners", "type": "partners"}],
            completed=True,
            submitted_data={
                "partners": [
                    {
                        "bsn": "999970136",
                        "affixes": "",
                        "initials": "P.",
                        "lastName": "Pauw",
                        "firstNames": "Pia",
                        "dateOfBirth": "1989-04-01",
                        "dateOfBirthPrecision": "date",
                    }
                ]
            },
            bsn="123456789",
            with_public_registration_reference=True,
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["partners"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        expected_values = {
            "partners": [
                {
                    "bsn": "999970136",
                    "affixes": "",
                    "initials": "P.",
                    "lastName": "Pauw",
                    "firstNames": "Pia",
                    "dateOfBirth": "1989-04-01",
                }
            ]
        }
        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "additionalProperties": False,
            "properties": {
                "partners": {
                    "items": {
                        "additionalProperties": False,
                        "properties": {
                            "affixes": {"type": "string"},
                            "bsn": {
                                "format": "nl-bsn",
                                "pattern": "^\\d{9}$",
                                "type": "string",
                            },
                            "dateOfBirth": {"format": "date", "type": "string"},
                            "firstNames": {"type": "string"},
                            "initials": {"type": "string"},
                            "lastName": {"type": "string"},
                        },
                        "required": ["bsn"],
                        "type": "object",
                    },
                    "title": "Partners",
                    "type": "array",
                }
            },
            "required": ["partners"],
            "type": "object",
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

    def test_children_components_schema_with_selection_disabled(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "children",
                    "type": "children",
                    "enableSelection": False,
                }
            ],
            completed=True,
            submitted_data={
                "children": [
                    {
                        "bsn": "999970100",
                        "affixes": "",
                        "initials": "O.",
                        "lastName": "Oostingh",
                        "firstNames": "Olle",
                        "dateOfBirth": datetime.date(2022, 2, 2),
                        "dateOfBirthPrecision": "date",
                        "__id": str(uuid4()),
                        "__addedManually": False,
                        "selected": None,
                    },
                    {
                        "bsn": "999970112",
                        "affixes": "",
                        "initials": "O.",
                        "lastName": "Oostingh",
                        "firstNames": "Onne",
                        "dateOfBirth": datetime.date(2022, 2, 2),
                        "dateOfBirthPrecision": "date",
                        "__id": str(uuid4()),
                        "__addedManually": False,
                        "selected": None,
                    },
                ],
            },
            bsn="999970094",
            with_public_registration_reference=True,
        )

        SubmissionValueVariableFactory.create(
            key="childrenImmutable",
            submission=submission,
            form_variable__user_defined=True,
            form_variable__name="Children immutable",
            form_variable__data_type="array",
            value=[
                {
                    "bsn": "999970100",
                    "affixes": "",
                    "initials": "O.",
                    "lastName": "Oostingh",
                    "firstNames": "Olle",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                },
                {
                    "bsn": "999970112",
                    "affixes": "",
                    "initials": "O.",
                    "lastName": "Oostingh",
                    "firstNames": "Onne",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                },
            ],
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["children", "childrenImmutable"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        expected_values = {
            "children": [
                {
                    "affixes": "",
                    "bsn": "999970100",
                    "dateOfBirth": "2022-02-02",
                    "firstNames": "Olle",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
                {
                    "affixes": "",
                    "bsn": "999970112",
                    "dateOfBirth": "2022-02-02",
                    "firstNames": "Onne",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
            ],
            "childrenImmutable": [
                {
                    "affixes": "",
                    "bsn": "999970100",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                    "firstNames": "Olle",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
                {
                    "affixes": "",
                    "bsn": "999970112",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                    "firstNames": "Onne",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
            ],
        }

        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "additionalProperties": False,
            "properties": {
                "children": {
                    "items": {
                        "additionalProperties": False,
                        "properties": {
                            "affixes": {"type": "string"},
                            "bsn": {
                                "format": "nl-bsn",
                                "pattern": "^\\d{9}$",
                                "type": "string",
                            },
                            "dateOfBirth": {"format": "date", "type": "string"},
                            "firstNames": {"type": "string"},
                            "initials": {"type": "string"},
                            "lastName": {"type": "string"},
                        },
                        "required": ["bsn"],
                        "type": "object",
                    },
                    "title": "Children",
                    "type": "array",
                },
                "childrenImmutable": {"title": "Children immutable", "type": "array"},
            },
            "required": ["children", "childrenImmutable"],
            "type": "object",
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

    def test_children_components_schema_with_selection_enabled(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "children",
                    "type": "children",
                    "enableSelection": True,
                }
            ],
            completed=True,
            submitted_data={
                "children": [
                    {
                        "bsn": "999970100",
                        "affixes": "",
                        "initials": "O.",
                        "lastName": "Oostingh",
                        "firstNames": "Olle",
                        "dateOfBirth": datetime.date(2022, 2, 2),
                        "dateOfBirthPrecision": "date",
                        "__id": str(uuid4()),
                        "__addedManually": False,
                        "selected": True,
                    },
                    {
                        "bsn": "999970112",
                        "affixes": "",
                        "initials": "O.",
                        "lastName": "Oostingh",
                        "firstNames": "Onne",
                        "dateOfBirth": datetime.date(2022, 2, 2),
                        "dateOfBirthPrecision": "date",
                        "__id": str(uuid4()),
                        "__addedManually": False,
                        "selected": False,
                    },
                ]
            },
            bsn="999970094",
            with_public_registration_reference=True,
        )

        SubmissionValueVariableFactory.create(
            key="childrenImmutable",
            submission=submission,
            form_variable__user_defined=True,
            form_variable__name="Children immutable",
            form_variable__data_type="array",
            value=[
                {
                    "bsn": "999970100",
                    "affixes": "",
                    "initials": "O.",
                    "lastName": "Oostingh",
                    "firstNames": "Olle",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                },
                {
                    "bsn": "999970112",
                    "affixes": "",
                    "initials": "O.",
                    "lastName": "Oostingh",
                    "firstNames": "Onne",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                },
            ],
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["children", "childrenImmutable"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        expected_values = {
            "children": [
                {
                    "affixes": "",
                    "bsn": "999970100",
                    "dateOfBirth": "2022-02-02",
                    "firstNames": "Olle",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
            ],
            "childrenImmutable": [
                {
                    "affixes": "",
                    "bsn": "999970100",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                    "firstNames": "Olle",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
                {
                    "affixes": "",
                    "bsn": "999970112",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                    "firstNames": "Onne",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
            ],
        }

        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "additionalProperties": False,
            "properties": {
                "children": {
                    "items": {
                        "additionalProperties": False,
                        "properties": {
                            "affixes": {"type": "string"},
                            "bsn": {
                                "format": "nl-bsn",
                                "pattern": "^\\d{9}$",
                                "type": "string",
                            },
                            "dateOfBirth": {"format": "date", "type": "string"},
                            "firstNames": {"type": "string"},
                            "initials": {"type": "string"},
                            "lastName": {"type": "string"},
                        },
                        "required": ["bsn"],
                        "type": "object",
                    },
                    "title": "Children",
                    "type": "array",
                },
                "childrenImmutable": {"title": "Children immutable", "type": "array"},
            },
            "required": ["children", "childrenImmutable"],
            "type": "object",
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

    def test_children_components_schema_with_added_manually_and_selection_enabled(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "children",
                    "type": "children",
                    "label": "Children",
                    "enableSelection": True,
                },
                {
                    "key": "extraChildDetails",
                    "type": "editgrid",
                    "label": "Extrachilddetails",
                    "groupLabel": "child",
                    "components": [
                        {
                            "type": "bsn",
                            "key": "bsn",
                            "label": "BSN",
                        },
                        {
                            "type": "textfield",
                            "key": "childName",
                            "label": "Child name",
                        },
                    ],
                },
            ],
            completed=True,
            submitted_data={
                "children": [
                    {
                        "bsn": "999970100",
                        "affixes": "",
                        "initials": "O.",
                        "lastName": "Oostingh",
                        "firstNames": "Olle",
                        "dateOfBirth": "2022-02-02",
                        "dateOfBirthPrecision": "date",
                        "selected": True,
                        "__addedManually": True,
                        "__id": str(uuid4()),
                    },
                    {
                        "bsn": "999970112",
                        "affixes": "",
                        "initials": "O.",
                        "lastName": "Oostingh",
                        "firstNames": "Onne",
                        "dateOfBirth": "2022-02-02",
                        "dateOfBirthPrecision": "date",
                        "selected": False,
                        "__addedManually": True,
                        "__id": str(uuid4()),
                    },
                ],
                "extraChildDetails": [
                    {"bsn": "999970100", "childName": "Olle"},
                ],
            },
            bsn="999970094",
            with_public_registration_reference=True,
        )

        SubmissionValueVariableFactory.create(
            key="childrenImmutable",
            submission=submission,
            form_variable__user_defined=True,
            form_variable__name="Children immutable",
            form_variable__data_type="array",
            value=[
                {
                    "bsn": "999970100",
                    "affixes": "",
                    "initials": "O.",
                    "lastName": "Oostingh",
                    "firstNames": "Olle",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                },
                {
                    "bsn": "999970112",
                    "affixes": "",
                    "initials": "O.",
                    "lastName": "Oostingh",
                    "firstNames": "Onne",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                },
            ],
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["children", "extraChildDetails", "childrenImmutable"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        expected_values = {
            "children": [
                {
                    "affixes": "",
                    "bsn": "999970100",
                    "dateOfBirth": "2022-02-02",
                    "firstNames": "Olle",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
            ],
            "childrenImmutable": [
                {
                    "affixes": "",
                    "bsn": "999970100",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                    "firstNames": "Olle",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
                {
                    "affixes": "",
                    "bsn": "999970112",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                    "firstNames": "Onne",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
            ],
            "extraChildDetails": [
                {"bsn": "999970100", "childName": "Olle"},
            ],
        }

        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "additionalProperties": False,
            "properties": {
                "children": {
                    "items": {
                        "additionalProperties": False,
                        "properties": {
                            "affixes": {"type": "string"},
                            "bsn": {
                                "format": "nl-bsn",
                                "pattern": "^\\d{9}$",
                                "type": "string",
                            },
                            "dateOfBirth": {"format": "date", "type": "string"},
                            "firstNames": {"type": "string"},
                            "initials": {"type": "string"},
                            "lastName": {"type": "string"},
                        },
                        "required": ["bsn"],
                        "type": "object",
                    },
                    "title": "Children",
                    "type": "array",
                },
                "childrenImmutable": {"title": "Children immutable", "type": "array"},
                "extraChildDetails": {
                    "items": {
                        "additionalProperties": False,
                        "properties": {
                            "bsn": {
                                "format": "nl-bsn",
                                "pattern": "^\\d{9}$",
                                "title": "BSN",
                                "type": "string",
                            },
                            "childName": {"title": "Child name", "type": "string"},
                        },
                        "required": ["bsn", "childName"],
                        "type": "object",
                    },
                    "title": "Extrachilddetails",
                    "type": "array",
                },
            },
            "required": ["children", "extraChildDetails", "childrenImmutable"],
            "type": "object",
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

    def test_children_components_schema_with_added_manually_and_selection_disabled(
        self,
    ):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "children",
                    "type": "children",
                    "enableSelection": False,
                },
            ],
            completed=True,
            submitted_data={
                "children": [
                    {
                        "bsn": "999970100",
                        "affixes": "",
                        "initials": "O.",
                        "lastName": "Oostingh",
                        "firstNames": "Olle",
                        "dateOfBirth": "2022-02-02",
                        "dateOfBirthPrecision": "date",
                        "selected": None,
                        "__addedManually": True,
                        "__id": str(uuid4()),
                    },
                    {
                        "bsn": "999970112",
                        "affixes": "",
                        "initials": "O.",
                        "lastName": "Oostingh",
                        "firstNames": "Onne",
                        "dateOfBirth": "2022-02-02",
                        "dateOfBirthPrecision": "date",
                        "selected": None,
                        "__addedManually": True,
                        "__id": str(uuid4()),
                    },
                ],
            },
            bsn="999970094",
            with_public_registration_reference=True,
        )

        SubmissionValueVariableFactory.create(
            key="childrenImmutable",
            submission=submission,
            form_variable__user_defined=True,
            form_variable__name="Children immutable",
            form_variable__data_type="array",
            value=[
                {
                    "bsn": "999970100",
                    "affixes": "",
                    "initials": "O.",
                    "lastName": "Oostingh",
                    "firstNames": "Olle",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                },
                {
                    "bsn": "999970112",
                    "affixes": "",
                    "initials": "O.",
                    "lastName": "Oostingh",
                    "firstNames": "Onne",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                },
            ],
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["children", "childrenImmutable"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        expected_values = {
            "children": [
                {
                    "bsn": "999970100",
                    "affixes": "",
                    "dateOfBirth": "2022-02-02",
                    "firstNames": "Olle",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
                {
                    "bsn": "999970112",
                    "affixes": "",
                    "initials": "O.",
                    "lastName": "Oostingh",
                    "firstNames": "Onne",
                    "dateOfBirth": "2022-02-02",
                },
            ],
            "childrenImmutable": [
                {
                    "affixes": "",
                    "bsn": "999970100",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                    "firstNames": "Olle",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
                {
                    "affixes": "",
                    "bsn": "999970112",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                    "firstNames": "Onne",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
            ],
        }

        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "additionalProperties": False,
            "properties": {
                "children": {
                    "items": {
                        "additionalProperties": False,
                        "properties": {
                            "affixes": {"type": "string"},
                            "bsn": {
                                "format": "nl-bsn",
                                "pattern": "^\\d{9}$",
                                "type": "string",
                            },
                            "dateOfBirth": {"format": "date", "type": "string"},
                            "firstNames": {"type": "string"},
                            "initials": {"type": "string"},
                            "lastName": {"type": "string"},
                        },
                        "required": ["bsn"],
                        "type": "object",
                    },
                    "title": "Children",
                    "type": "array",
                },
                "childrenImmutable": {"title": "Children immutable", "type": "array"},
            },
            "required": ["children", "childrenImmutable"],
            "type": "object",
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

    def test_children_components_schema_with_two_steps_and_selection_disabled(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "children",
                    "type": "children",
                    "label": "Children",
                    "enableSelection": False,
                },
                {
                    "key": "extraChildDetails",
                    "type": "editgrid",
                    "label": "Extrachilddetails",
                    "groupLabel": "child",
                    "components": [
                        {
                            "type": "bsn",
                            "key": "bsn",
                            "label": "BSN",
                        },
                        {
                            "type": "textfield",
                            "key": "childName",
                            "label": "Child name",
                        },
                    ],
                },
            ],
            completed=True,
            submitted_data={
                "children": [
                    {
                        "bsn": "999970100",
                        "affixes": "",
                        "initials": "O.",
                        "lastName": "Oostingh",
                        "firstNames": "Olle",
                        "dateOfBirth": "2022-02-02",
                        "dateOfBirthPrecision": "date",
                        "selected": None,
                        "__addedManually": False,
                        "__id": str(uuid4()),
                    },
                    {
                        "bsn": "999970112",
                        "affixes": "",
                        "initials": "O.",
                        "lastName": "Oostingh",
                        "firstNames": "Onne",
                        "dateOfBirth": "2022-02-02",
                        "dateOfBirthPrecision": "date",
                        "selected": None,
                        "__addedManually": False,
                        "__id": str(uuid4()),
                    },
                ],
                "extraChildDetails": [
                    {"bsn": "999970100", "childName": "Olle"},
                    {"bsn": "999970112", "childName": "Onne"},
                ],
            },
            bsn="999970094",
            with_public_registration_reference=True,
        )

        SubmissionValueVariableFactory.create(
            key="childrenImmutable",
            submission=submission,
            form_variable__user_defined=True,
            form_variable__name="Children immutable",
            form_variable__data_type="array",
            value=[
                {
                    "bsn": "999970100",
                    "affixes": "",
                    "initials": "O.",
                    "lastName": "Oostingh",
                    "firstNames": "Olle",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                },
                {
                    "bsn": "999970112",
                    "affixes": "",
                    "initials": "O.",
                    "lastName": "Oostingh",
                    "firstNames": "Onne",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                },
            ],
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["children", "extraChildDetails", "childrenImmutable"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        expected_values = {
            "children": [
                {
                    "affixes": "",
                    "bsn": "999970100",
                    "dateOfBirth": "2022-02-02",
                    "firstNames": "Olle",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
                {
                    "affixes": "",
                    "bsn": "999970112",
                    "dateOfBirth": "2022-02-02",
                    "firstNames": "Onne",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
            ],
            "childrenImmutable": [
                {
                    "affixes": "",
                    "bsn": "999970100",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                    "firstNames": "Olle",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
                {
                    "affixes": "",
                    "bsn": "999970112",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                    "firstNames": "Onne",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
            ],
            "extraChildDetails": [
                {"bsn": "999970100", "childName": "Olle"},
                {"bsn": "999970112", "childName": "Onne"},
            ],
        }

        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "additionalProperties": False,
            "properties": {
                "children": {
                    "items": {
                        "additionalProperties": False,
                        "properties": {
                            "affixes": {"type": "string"},
                            "bsn": {
                                "format": "nl-bsn",
                                "pattern": "^\\d{9}$",
                                "type": "string",
                            },
                            "dateOfBirth": {"format": "date", "type": "string"},
                            "firstNames": {"type": "string"},
                            "initials": {"type": "string"},
                            "lastName": {"type": "string"},
                        },
                        "required": ["bsn"],
                        "type": "object",
                    },
                    "title": "Children",
                    "type": "array",
                },
                "childrenImmutable": {"title": "Children immutable", "type": "array"},
                "extraChildDetails": {
                    "items": {
                        "additionalProperties": False,
                        "properties": {
                            "bsn": {
                                "format": "nl-bsn",
                                "pattern": "^\\d{9}$",
                                "title": "BSN",
                                "type": "string",
                            },
                            "childName": {"title": "Child name", "type": "string"},
                        },
                        "required": ["bsn", "childName"],
                        "type": "object",
                    },
                    "title": "Extrachilddetails",
                    "type": "array",
                },
            },
            "required": ["children", "extraChildDetails", "childrenImmutable"],
            "type": "object",
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

    def test_children_components_schema_with_two_steps_and_selection_enabled(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "children",
                    "type": "children",
                    "enableSelection": True,
                },
                {
                    "key": "extraChildDetails",
                    "type": "editgrid",
                    "label": "Extrachilddetails",
                    "groupLabel": "child",
                    "components": [
                        {
                            "type": "bsn",
                            "key": "bsn",
                            "label": "BSN",
                        },
                        {
                            "type": "textfield",
                            "key": "childName",
                            "label": "Child name",
                        },
                    ],
                },
            ],
            completed=True,
            submitted_data={
                "children": [
                    {
                        "bsn": "999970100",
                        "affixes": "",
                        "initials": "O.",
                        "lastName": "Oostingh",
                        "firstNames": "Olle",
                        "dateOfBirth": "2022-02-02",
                        "dateOfBirthPrecision": "date",
                        "selected": True,
                        "__addedManually": False,
                        "__id": str(uuid4()),
                    },
                    {
                        "bsn": "999970112",
                        "affixes": "",
                        "initials": "O.",
                        "lastName": "Oostingh",
                        "firstNames": "Onne",
                        "dateOfBirth": "2022-02-02",
                        "dateOfBirthPrecision": "date",
                        "selected": False,
                        "__addedManually": False,
                        "__id": str(uuid4()),
                    },
                ],
                "extraChildDetails": [
                    {"bsn": "999970100", "childName": "Olle"},
                ],
            },
            bsn="999970094",
            with_public_registration_reference=True,
        )

        SubmissionValueVariableFactory.create(
            key="childrenImmutable",
            submission=submission,
            form_variable__user_defined=True,
            form_variable__name="Children immutable",
            form_variable__data_type="array",
            value=[
                {
                    "bsn": "999970100",
                    "affixes": "",
                    "initials": "O.",
                    "lastName": "Oostingh",
                    "firstNames": "Olle",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                },
                {
                    "bsn": "999970112",
                    "affixes": "",
                    "initials": "O.",
                    "lastName": "Oostingh",
                    "firstNames": "Onne",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                },
            ],
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["children", "extraChildDetails", "childrenImmutable"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        expected_values = {
            "children": [
                {
                    "affixes": "",
                    "bsn": "999970100",
                    "dateOfBirth": "2022-02-02",
                    "firstNames": "Olle",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
            ],
            "childrenImmutable": [
                {
                    "affixes": "",
                    "bsn": "999970100",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                    "firstNames": "Olle",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
                {
                    "affixes": "",
                    "bsn": "999970112",
                    "dateOfBirth": "2022-02-02",
                    "dateOfBirthPrecision": "date",
                    "firstNames": "Onne",
                    "initials": "O.",
                    "lastName": "Oostingh",
                },
            ],
            "extraChildDetails": [
                {"bsn": "999970100", "childName": "Olle"},
            ],
        }

        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "additionalProperties": False,
            "properties": {
                "children": {
                    "items": {
                        "additionalProperties": False,
                        "properties": {
                            "affixes": {"type": "string"},
                            "bsn": {
                                "format": "nl-bsn",
                                "pattern": "^\\d{9}$",
                                "type": "string",
                            },
                            "dateOfBirth": {"format": "date", "type": "string"},
                            "firstNames": {"type": "string"},
                            "initials": {"type": "string"},
                            "lastName": {"type": "string"},
                        },
                        "required": ["bsn"],
                        "type": "object",
                    },
                    "title": "Children",
                    "type": "array",
                },
                "childrenImmutable": {"title": "Children immutable", "type": "array"},
                "extraChildDetails": {
                    "items": {
                        "additionalProperties": False,
                        "properties": {
                            "bsn": {
                                "format": "nl-bsn",
                                "pattern": "^\\d{9}$",
                                "title": "BSN",
                                "type": "string",
                            },
                            "childName": {"title": "Child name", "type": "string"},
                        },
                        "required": ["bsn", "childName"],
                        "type": "object",
                    },
                    "title": "Extrachilddetails",
                    "type": "array",
                },
            },
            "required": ["children", "extraChildDetails", "childrenImmutable"],
            "type": "object",
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

    def test_serialize_empty_datelike_fields_to_empty_string_option_enabled(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "date",
                    "type": "date",
                    "label": "Date",
                },
                {
                    "key": "datetime",
                    "type": "datetime",
                    "label": "Datetime",
                },
                {
                    "key": "time",
                    "type": "time",
                    "label": "Time",
                },
            ],
            completed=True,
            submitted_data={
                "date": None,
                "datetime": None,
                "time": None,
            },
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["date", "datetime", "time"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": True,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        expected_values = {
            "date": "",
            "datetime": "",
            "time": "",
        }
        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "additionalProperties": False,
            "properties": {
                "date": {
                    "title": "Date",
                    "oneOf": [
                        {
                            "type": ["string", "null"],
                            "format": "date",
                        },
                        {
                            "const": "",
                        },
                    ],
                },
                "datetime": {
                    "title": "Datetime",
                    "oneOf": [
                        {
                            "type": ["string", "null"],
                            "format": "date-time",
                        },
                        {
                            "const": "",
                        },
                    ],
                },
                "time": {
                    "title": "Time",
                    "oneOf": [
                        {
                            "type": ["string", "null"],
                            "format": "time",
                        },
                        {
                            "const": "",
                        },
                    ],
                },
            },
            "required": ["date", "datetime", "time"],
            "type": "object",
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )

    def test_serialize_empty_datelike_fields_to_empty_string_option_disabled(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "key": "date",
                    "type": "date",
                    "label": "Date",
                },
                {
                    "key": "datetime",
                    "type": "datetime",
                    "label": "Datetime",
                },
                {
                    "key": "time",
                    "type": "time",
                    "label": "Time",
                },
            ],
            completed=True,
            submitted_data={
                "date": None,
                "datetime": None,
                "time": None,
            },
        )

        options: GenericJSONOptions = {
            "service": self.json_dump_service,
            "path": "json_plugin",
            "variables": ["date", "datetime", "time"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        expected_values = {
            "date": None,
            "datetime": None,
            "time": None,
        }
        expected_schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "additionalProperties": False,
            "properties": {
                "date": {
                    "title": "Date",
                    "oneOf": [
                        {
                            "type": ["string", "null"],
                            "format": "date",
                        },
                        {
                            "const": "",
                        },
                    ],
                },
                "datetime": {
                    "title": "Datetime",
                    "oneOf": [
                        {
                            "type": ["string", "null"],
                            "format": "date-time",
                        },
                        {
                            "const": "",
                        },
                    ],
                },
                "time": {
                    "title": "Time",
                    "oneOf": [
                        {
                            "type": ["string", "null"],
                            "format": "time",
                        },
                        {
                            "const": "",
                        },
                    ],
                },
            },
            "required": ["date", "datetime", "time"],
            "type": "object",
        }

        result = json_plugin.register_submission(submission, options)
        assert result is not None

        with self.subTest("values"):
            self.assertEqual(result["api_response"]["data"]["values"], expected_values)

        with self.subTest("schema"):
            self.assertEqual(
                result["api_response"]["data"]["values_schema"], expected_schema
            )


class GenericJSONRequestTests(TestCase):
    maxDiff = None

    def test_data_is_encoded_to_json_once(self):
        submission = SubmissionFactory.from_components(
            [
                {"key": "firstName", "type": "textfield"},
                {"key": "lastName", "type": "textfield"},
            ],
            completed=True,
            submitted_data={
                "firstName": "We Are",
                "lastName": "Checking",
            },
            bsn="123456789",
            with_public_registration_reference=True,
        )

        options: GenericJSONOptions = {
            "service": ServiceFactory.create(
                api_root="http://example.com/", auth_type=AuthTypes.no_auth
            ),
            "path": "",
            "variables": ["auth_bsn", "firstName"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }
        json_plugin = GenericJSONRegistration("json_registration_plugin")

        expected_data_sent = {
            "values": {
                "auth_bsn": "123456789",
                "firstName": "We Are",
            },
            "values_schema": {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "object",
                "properties": {
                    "auth_bsn": {
                        "title": "BSN",
                        "description": (
                            "Uniquely identifies the authenticated person. This "
                            "value follows the rules for Dutch social security "
                            "numbers."
                        ),
                        "type": "string",
                        "pattern": "^\\d{9}$|^$",
                        "format": "nl-bsn",
                    },
                    "firstName": {"title": "Firstname", "type": "string"},
                },
                "required": ["auth_bsn", "firstName"],
                "additionalProperties": False,
            },
            "metadata": {},
            "metadata_schema": {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "object",
                "properties": {},
                "required": [],
                "additionalProperties": False,
            },
        }

        with requests_mock.Mocker() as m:
            m.register_uri("POST", "http://example.com/")
            result = json_plugin.register_submission(submission, options)
        assert result is not None

        self.assertEqual(m.last_request.body, json.dumps(expected_data_sent))


class GenericJSONVendorHintTests(SimpleTestCase):
    def test_get_vendor_hint_uses_service_api_root(self):
        plugin = GenericJSONRegistration("generic-json")
        options: GenericJSONOptions = {
            "service": ServiceFactory.build(api_root="https://json.example/api/"),
            "path": "",
            "variables": ["now"],
            "fixed_metadata_variables": [],
            "additional_metadata_variables": [],
            "transform_to_list": [],
            "use_empty_string_for_empty_datelike_variables": False,
        }

        self.assertEqual(
            list(plugin.get_vendor_hints(options)),
            ["https://json.example/api/"],
        )
