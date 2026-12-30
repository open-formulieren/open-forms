from django.test import TestCase, tag
from django.urls import reverse

from furl import furl
from privates.test import temp_private_root
from rest_framework import status
from rest_framework.test import APITestCase

from openforms.formio.tests.factories import SubmittedFileFactory
from openforms.forms.tests.factories import FormFactory, FormStepFactory
from openforms.submissions.models import SubmissionFileAttachment
from openforms.submissions.tests.factories import (
    SubmissionFactory,
    SubmissionFileAttachmentFactory,
    SubmissionStepFactory,
)
from openforms.submissions.tests.mixins import SubmissionsMixin
from openforms.utils.urls import build_absolute_uri

COMPONENTS_1 = [
    # visible component, leaf node
    {
        "type": "textfield",
        "key": "input1",
        "label": "Input 1",
        "hidden": False,
    },
    # hidden component, leaf node
    {
        "type": "textfield",
        "key": "input2",
        "label": "Input 2",
        "hidden": True,
    },
]


COMPONENTS_2 = [  # container: visible fieldset with visible children
    {
        "type": "fieldset",
        "key": "fieldsetVisibleChildren",
        "label": "A container with visible children",
        "hidden": False,
        "components": [
            {
                "type": "textfield",
                "key": "input3",
                "label": "Input 3",
                "hidden": True,
            },
            {
                "type": "textfield",
                "key": "input4",
                "label": "Input 4",
                "hidden": False,
            },
        ],
    },
    # container: hidden fieldset with visible children
    {
        "type": "fieldset",
        "key": "hiddenFieldsetVisibleChildren",
        "label": "A hidden container with visible children",
        "hidden": True,
        "components": [
            {
                "type": "textfield",
                "key": "input5",
                "label": "Input 5",
                "hidden": True,
            },
            {
                "type": "textfield",
                "key": "input6",
                "label": "Input 6",
                "hidden": False,
            },
        ],
    },
]


class SubmissionSummaryRendererTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        form = FormFactory.create()
        form_step1 = FormStepFactory.create(
            form=form,
            form_definition__configuration={"components": COMPONENTS_1},
            form_definition__slug="fd-0",
            form_definition__name="Form Definition 0",
        )
        form_step2 = FormStepFactory.create(
            form=form,
            form_definition__configuration={"components": COMPONENTS_2},
            form_definition__slug="fd-1",
            form_definition__name="Form Definition 1",
        )

        submission = SubmissionFactory.create(form=form)

        SubmissionStepFactory.create(
            submission=submission,
            form_step=form_step1,
            data={
                "input1": "first input",
            },
        )
        SubmissionStepFactory.create(
            submission=submission,
            form_step=form_step2,
            data={
                "input2": "second input",
                "input4": "fourth input",
            },
        )

        cls.submission = submission

    def test_get_registration_summary_page(self):
        data = self.submission.render_summary_page()

        self.assertEqual(2, len(data))

        step1, step2 = data

        self.assertEqual("fd-0", step1["slug"])
        self.assertEqual("Form Definition 0", step1["name"])
        self.assertEqual(1, len(step1["data"]))  # input1
        self.assertIn("name", step1["data"][0])
        self.assertIn("value", step1["data"][0])
        self.assertIn("component", step1["data"][0])

        self.assertEqual("fd-1", step2["slug"])
        self.assertEqual("Form Definition 1", step2["name"])
        self.assertEqual(2, len(step2["data"]))  # fieldsetVisibleChildren and input3
        self.assertIn("name", step2["data"][0])
        self.assertIn("value", step2["data"][0])
        self.assertIn("component", step2["data"][0])

    def test_check_summary_renderer_queries(self):
        """Make sure we are not making a query to retrieve the form definition for each step"""

        # 1. Get form steps
        # 2. Get submission steps
        # 3. Get form variables
        # 4. Get submission variables
        # 5. Get form logic
        # 6. Get auth info
        with self.assertNumQueries(6):
            self.submission.render_summary_page()

    def test_editgrid_summary(self):
        form_step = FormStepFactory.create(
            form_definition__configuration={
                "components": [
                    {
                        "key": "repeatingGroup",
                        "type": "editgrid",
                        "label": "Repeating Group",
                        "groupLabel": "item",
                        "components": [
                            {
                                "key": "someText",
                                "type": "textfield",
                                "label": "Some text",
                            },
                            {
                                "key": "someNumber",
                                "type": "number",
                                "label": "Some number",
                            },
                        ],
                    }
                ]
            },
            form_definition__slug="fd-0",
            form_definition__name="Form Definition 0",
        )

        submission = SubmissionFactory.create(form=form_step.form)

        SubmissionStepFactory.create(
            submission=submission,
            form_step=form_step,
            data={
                "repeatingGroup": [
                    {"someText": "One", "someNumber": 1},
                    {"someText": "Two", "someNumber": 2},
                ],
            },
        )

        data = submission.render_summary_page()
        step_data = data[0]["data"]

        # 1 Header for the whole repeating group + (1 Header for the single group + 2 nodes for the data)x2
        self.assertEqual(7, len(step_data))

        # Test that the nodes for the header of the whole group and
        # the headers of each repeated item don't have a value
        whole_group = step_data[0]
        first_item = step_data[1]
        second_item = step_data[4]

        self.assertIsNone(whole_group["value"])
        self.assertIsNone(first_item["value"])
        self.assertIsNone(second_item["value"])

    def test_editgrid_summary_with_conditions_within_iteration(self):
        form_step = FormStepFactory.create(
            form_definition__configuration={
                "components": [
                    {
                        "key": "repeatingGroup",
                        "type": "editgrid",
                        "label": "Repeating Group",
                        "groupLabel": "item",
                        "components": [
                            {
                                "key": "radioCondition",
                                "type": "radio",
                                "label": "Radio Condition",
                                "values": [
                                    {"label": "A", "value": "a"},
                                    {"label": "B", "value": "b"},
                                ],
                            },
                            {
                                "key": "conditionallyVisible",
                                "type": "textfield",
                                "label": "Conditionally visible field",
                                "conditional": {
                                    "eq": "a",
                                    "show": True,
                                    "when": "repeatingGroup.radioCondition",
                                },
                            },
                        ],
                    }
                ]
            },
            form_definition__slug="fd-0",
            form_definition__name="Form Definition 0",
        )

        submission = SubmissionFactory.create(form=form_step.form)

        SubmissionStepFactory.create(
            submission=submission,
            form_step=form_step,
            data={
                "repeatingGroup": [
                    {"radioCondition": "a", "conditionallyVisible": "Some data"},
                    {"radioCondition": "b"},
                ],
            },
        )

        data = submission.render_summary_page()
        step_data = data[0]["data"]

        # 1 Header for the whole repeating group + (1 Header for the single group + 2 nodes for the radio/textfield)
        # + (1 Header for the single group + 1 nodes for the radio)
        self.assertEqual(6, len(step_data))

        conditional_textfield = step_data[3]

        self.assertEqual(conditional_textfield["value"], "Some data")

    def test_namespaced_editgrid_summary_with_conditions_in_iteration(self):
        form_step = FormStepFactory.create(
            form_definition__configuration={
                "components": [
                    {
                        "key": "rootRadioCondition",
                        "type": "radio",
                        "label": "Root Radio Condition",
                        "values": [
                            {"label": "C", "value": "c"},
                            {"label": "D", "value": "d"},
                        ],
                    },
                    {
                        "key": "container.repeatingGroup",
                        "type": "editgrid",
                        "label": "Repeating Group",
                        "groupLabel": "item",
                        "components": [
                            {
                                "key": "radioCondition",
                                "type": "radio",
                                "label": "Radio Condition",
                                "values": [
                                    {"label": "A", "value": "a"},
                                    {"label": "B", "value": "b"},
                                ],
                            },
                            {
                                "key": "conditionallyVisible",
                                "type": "textfield",
                                "label": "Conditionally visible field",
                                "conditional": {
                                    "eq": "a",
                                    "show": True,
                                    "when": "container.repeatingGroup.radioCondition",
                                },
                            },
                            {
                                "key": "conditionallyVisible2",
                                "type": "textfield",
                                "label": "Conditionally visible field 2",
                                "conditional": {
                                    "eq": "c",
                                    "show": True,
                                    "when": "rootRadioCondition",
                                },
                            },
                        ],
                    },
                ]
            },
            form_definition__slug="fd-0",
            form_definition__name="Form Definition 0",
        )

        submission = SubmissionFactory.create(form=form_step.form)

        SubmissionStepFactory.create(
            submission=submission,
            form_step=form_step,
            data={
                "rootRadioCondition": "c",
                "container": {
                    "repeatingGroup": [
                        {
                            "radioCondition": "a",
                            "conditionallyVisible": "Some data",
                            "conditionallyVisible2": "Some more data",
                        },
                        {
                            "radioCondition": "b",
                            "conditionallyVisible2": "Even more data",
                        },
                    ]
                },
            },
        )

        data = submission.render_summary_page()
        step_data = data[0]["data"]

        # 1 Header for the whole repeating group +
        # 1 Header for the root radio +
        # (1 Header for the single group + 3 nodes for the radio/textfields) +
        # (1 Header for the single group + 2 nodes for the radio/textfield)
        self.assertEqual(9, len(step_data))

        conditional_textfield1 = step_data[4]
        self.assertEqual(conditional_textfield1["value"], "Some data")

        conditional_textfield2 = step_data[5]
        self.assertEqual(conditional_textfield2["value"], "Some more data")

        conditional_textfield3 = step_data[8]
        self.assertEqual(conditional_textfield3["value"], "Even more data")

    @tag("gh-6181")
    def test_namespaced_editgrid_summary_with_conditions_in_iteration_with_selectboxes(
        self,
    ):
        form_step = FormStepFactory.create(
            form_definition__configuration={
                "components": [
                    {
                        "key": "rootSelectboxesCondition",
                        "type": "selectboxes",
                        "label": "Root Selectboxes Condition",
                        "values": [
                            {"label": "C", "value": "c"},
                            {"label": "D", "value": "d"},
                        ],
                    },
                    {
                        "key": "container.repeatingGroup",
                        "type": "editgrid",
                        "label": "Repeating Group",
                        "groupLabel": "item",
                        "components": [
                            {
                                "key": "selectboxesCondition",
                                "type": "selectboxes",
                                "label": "Selectboxes Condition",
                                "values": [
                                    {"label": "A", "value": "a"},
                                    {"label": "B", "value": "b"},
                                ],
                            },
                            {
                                "key": "conditionallyVisible",
                                "type": "textfield",
                                "label": "Conditionally visible field",
                                "conditional": {
                                    "eq": "a",
                                    "show": True,
                                    "when": "container.repeatingGroup.selectboxesCondition",
                                },
                            },
                            {
                                "key": "conditionallyVisible2",
                                "type": "textfield",
                                "label": "Conditionally visible field 2",
                                "conditional": {
                                    "eq": "c",
                                    "show": True,
                                    "when": "rootSelectboxesCondition",
                                },
                            },
                        ],
                    },
                ]
            },
            form_definition__slug="fd-0",
            form_definition__name="Form Definition 0",
        )

        submission = SubmissionFactory.create(form=form_step.form)

        SubmissionStepFactory.create(
            submission=submission,
            form_step=form_step,
            data={
                "rootSelectboxesCondition": {"c": True, "d": False},
                "container": {
                    "repeatingGroup": [
                        {
                            "selectboxesCondition": {"a": True, "b": False},
                            "conditionallyVisible": "Some data",
                            "conditionallyVisible2": "Some more data",
                        },
                        {
                            "selectboxesCondition": {"a": False, "b": True},
                            "conditionallyVisible2": "Even more data",
                        },
                    ]
                },
            },
        )

        data = submission.render_summary_page()
        step_data = data[0]["data"]

        # 1 Header for the whole repeating group +
        # 1 Header for the root selectboxes +
        # (1 Header for the single group + 3 nodes for the selectboxes/textfields) +
        # (1 Header for the single group + 2 nodes for the selectboxes/textfield)
        self.assertEqual(9, len(step_data))

        conditional_textfield1 = step_data[4]
        self.assertEqual(conditional_textfield1["value"], "Some data")

        conditional_textfield2 = step_data[5]
        self.assertEqual(conditional_textfield2["value"], "Some more data")

        conditional_textfield3 = step_data[8]
        self.assertEqual(conditional_textfield3["value"], "Even more data")

    @tag("gh-3778")
    def test_content_component_summary_has_empty_label(self):
        form_step = FormStepFactory.create(
            form_definition__configuration={
                "components": [
                    {
                        "key": "content",
                        "type": "content",
                        "label": "Content",
                        "html": "<p>Some data</p>",
                        "showInSummary": True,
                    }
                ]
            },
            form_definition__slug="fd-0",
            form_definition__name="Form Definition 0",
        )

        submission = SubmissionFactory.create(form=form_step.form)

        data = submission.render_summary_page()
        step_data = data[0]["data"]

        # 1 node for the content component
        self.assertEqual(1, len(step_data))
        self.assertEqual(step_data[0]["name"], "")

    @tag("gh-5980")
    def test_with_conditional_logic(self):
        form = FormFactory.create()
        step = FormStepFactory.create(
            form=form,
            form_definition__configuration={
                "components": [
                    {
                        "type": "checkbox",
                        "key": "checkbox",
                        "label": "Checkbox",
                    },
                    {
                        "type": "radio",
                        "key": "radio",
                        "label": "Radio",
                        "values": [
                            {"label": "A", "value": "a"},
                            {"label": "B", "value": "b"},
                        ],
                        "conditional": {"show": False, "when": "checkbox", "eq": True},
                        "clearOnHide": True,
                    },
                    {
                        "type": "textfield",
                        "key": "textfield",
                        "label": "Textfield",
                        "clearOnHide": True,
                        "conditional": {
                            "show": False,
                            "when": "radio",
                            "eq": "",
                        },
                    },
                ]
            },
        )

        submission = SubmissionFactory.create(form=form)
        # Simulate submitting a step with checkbox checked. Note that because of the
        # conditionals, neither "radio" nor "textfield" is visible, which means they
        # will not be included in the submitted step data -> no submission value
        # variables will be created in the database.
        SubmissionStepFactory.create(
            submission=submission, form_step=step, data={"checkbox": True}
        )

        data = submission.render_summary_page()
        step_data = data[0]["data"]

        # Only the checkbox should be visible in the overview
        self.assertEqual(len(step_data), 1)
        self.assertEqual(step_data[0]["name"], "Checkbox")


@temp_private_root()
class SubmissionCompletionTests(SubmissionsMixin, APITestCase):
    def test_summary_page_endpoint(self):
        form = FormFactory.create()
        form_step1 = FormStepFactory.create(
            form=form,
            form_definition__configuration={"components": COMPONENTS_1},
        )
        form_step2 = FormStepFactory.create(
            form=form,
            form_definition__configuration={"components": COMPONENTS_2},
        )

        submission = SubmissionFactory.create(form=form)

        SubmissionStepFactory.create(
            submission=submission,
            form_step=form_step1,
            data={
                "input1": "first input",
            },
        )
        SubmissionStepFactory.create(
            submission=submission,
            form_step=form_step2,
            data={
                "input2": "second input",
                "input4": "fourth input",
            },
        )

        self._add_submission_to_session(submission)

        url = reverse("api:submission-summary", kwargs={"uuid": submission.uuid})
        response = self.client.get(url)

        self.assertEqual(status.HTTP_200_OK, response.status_code)

        data = response.json()

        self.assertEqual(2, len(data))

    @tag("gh-5885")
    def test_summary_with_date_prefill(self):
        form = FormFactory.create()
        submission = SubmissionFactory.create(form=form)
        SubmissionStepFactory.create(
            submission=submission,
            form_step__form_definition__configuration={
                "components": [
                    {
                        "key": "date",
                        "type": "date",
                        "label": "Date",
                        "prefill": {
                            "plugin": "test-prefill",
                            "attribute": "dateOfBirth",
                        },
                    },
                    {
                        "key": "date_empty",
                        "type": "date",
                        "label": "Date empty",
                        "prefill": {
                            "plugin": "test-prefill",
                            "attribute": "dateOfBirth",
                        },
                    },
                ]
            },
            data={"date": "2000-01-01", "date_empty": ""},
        )
        self._add_submission_to_session(submission)

        url = reverse("api:submission-summary", kwargs={"uuid": submission.uuid})
        response = self.client.get(url)

        self.assertEqual(status.HTTP_200_OK, response.status_code)

    @tag("gh-6142")
    def test_summary_with_editgrid_items_that_have_conditional_visibility(self):
        submission = SubmissionFactory.from_components(
            [
                {
                    "type": "fieldset",
                    "key": "fieldset",
                    "label": "fieldset",
                    "components": [
                        {"type": "textfield", "key": "textfield", "label": "textfield"}
                    ],
                },
                {
                    "type": "editgrid",
                    "key": "herhalendeGroep",
                    "label": "editgrid",
                    "groupLabel": "Item",
                    "components": [
                        {
                            "type": "textfield",
                            "key": "tekstveld0",
                            "label": "Tekstveld0",
                        },
                        {
                            "type": "textfield",
                            "key": "tekstveld1",
                            "label": "Tekstveld1",
                        },
                        {
                            "type": "checkbox",
                            "key": "selectievakje",
                            "label": "Selectievakje",
                        },
                        {
                            "type": "fieldset",
                            "key": "veldengroep",
                            "label": "Veldengroep",
                            "conditional": {
                                "eq": True,
                                "show": True,
                                "when": "herhalendeGroep.selectievakje",
                            },
                            "components": [
                                {
                                    "type": "textfield",
                                    "key": "tekstveld2",
                                    "label": "Tekstveld2",
                                },
                                {
                                    "type": "textfield",
                                    "key": "tekstveld3",
                                    "label": "Tekstveld3",
                                },
                            ],
                        },
                    ],
                },
            ],
            submitted_data={
                "textfield": "zzz",
                "herhalendeGroep": [
                    {
                        "tekstveld0": "a",
                        "tekstveld1": "b",
                        "selectievakje": True,
                        "tekstveld2": "c",
                        "tekstveld3": "d",
                    },
                    {
                        "tekstveld0": "e",
                        "tekstveld1": "f",
                        "selectievakje": False,
                    },
                ],
            },
            with_report=True,
        )
        self._add_submission_to_session(submission)

        with self.subTest("summary endpoint data"):
            url = reverse("api:submission-summary", kwargs={"uuid": submission.uuid})

            response = self.client.get(url)

            self.assertEqual(response.status_code, status.HTTP_200_OK)
            summary_data = response.json()[0]["data"]

            expected = [
                ("fieldset", None),
                ("textfield", "zzz"),
                ("editgrid", None),
                ("Item 1", None),
                ("Tekstveld0", "a"),
                ("Tekstveld1", "b"),
                ("Selectievakje", True),
                ("Veldengroep", None),
                ("Tekstveld2", "c"),
                ("Tekstveld3", "d"),
                ("Item 2", None),
                ("Tekstveld0", "e"),
                ("Tekstveld1", "f"),
                ("Selectievakje", False),
            ]
            self.assertEqual(len(summary_data), len(expected))
            for index, (name, value) in enumerate(expected):
                with self.subTest(label=name, expected_value=value):
                    summary_item = summary_data[index]
                    self.assertEqual(summary_item["name"], name)
                    self.assertEqual(summary_item["value"], value)

        with self.subTest("summary pdf generation"):
            html = submission.report.generate_submission_report_pdf()

            self.assertIn("Tekstveld0", html)
            self.assertIn("Tekstveld1", html)
            self.assertIn("Tekstveld2", html)
            self.assertIn("Tekstveld3", html)

    @tag("gh-6888")
    def test_summary_completed_with_file_upload_and_cosign_uses_file_attachments(self):
        submission = SubmissionFactory.from_components(
            [
                {"type": "cosign", "key": "cosign"},
                {
                    "type": "file",
                    "key": "file",
                    "label": "Upload",
                    "file": {"type": []},
                },
            ],
            submitted_data={
                "cosign": "test@example.com",
                "file": [SubmittedFileFactory.build()],
            },
            completed=True,
        )
        SubmissionFileAttachmentFactory.create(
            submission_step=submission.steps[0],
            submission_variable__key="file",
        )
        assert SubmissionFileAttachment.objects.count() == 1
        attachment = SubmissionFileAttachment.objects.get()

        self._add_submission_to_session(submission)
        url = reverse("api:submission-summary", kwargs={"uuid": submission.uuid})
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        summary_data = response.json()[0]["data"]

        # The summary item for the file upload component should use the submission
        # attachment download link
        expected_download_path = reverse(
            "submissions:attachment-download", kwargs={"uuid": attachment.uuid}
        )
        expected_download_url = furl(build_absolute_uri(expected_download_path)).add(
            {"hash": attachment.content_hash}
        )
        upload_summary_item = summary_data[1]
        self.assertEqual(upload_summary_item["name"], "Upload")
        self.assertEqual(
            upload_summary_item["value"][0]["url"], str(expected_download_url)
        )

    @tag("gh-7020")
    def test_summary_with_fieldset_items_that_have_conditional_visibility_inside_editgrid(
        self,
    ):
        submission = SubmissionFactory.from_components(
            [
                {
                    "type": "editgrid",
                    "key": "editgrid1",
                    "label": "Editgrid with positive conditional visibility",
                    "groupLabel": "Item",
                    "components": [
                        {
                            "type": "fieldset",
                            "key": "fieldset1",
                            "label": "Fieldset",
                            "components": [
                                {
                                    "type": "checkbox",
                                    "key": "trigger1",
                                    "label": "Trigger1",
                                },
                                {
                                    "type": "textfield",
                                    "key": "textfield1",
                                    "label": "Textfield1",
                                    "conditional": {
                                        "eq": True,
                                        "show": True,
                                        "when": "editgrid1.trigger1",
                                    },
                                },
                            ],
                        },
                    ],
                },
                {
                    "type": "editgrid",
                    "key": "editgrid2",
                    "label": "Editgrid with negative conditional visibility",
                    "groupLabel": "Item",
                    "components": [
                        {
                            "type": "fieldset",
                            "key": "fieldset2",
                            "label": "Fieldset",
                            "components": [
                                {
                                    "type": "checkbox",
                                    "key": "trigger2",
                                    "label": "Trigger2",
                                },
                                {
                                    "type": "textfield",
                                    "key": "textfield2",
                                    "label": "Textfield2",
                                    "conditional": {
                                        "eq": False,
                                        "show": False,
                                        "when": "editgrid2.trigger2",
                                    },
                                },
                            ],
                        },
                    ],
                },
            ],
            submitted_data={
                "editgrid1": [
                    {
                        "trigger1": True,
                        "textfield1": "hello",
                    },
                    {
                        "trigger1": False,
                    },
                ],
                "editgrid2": [
                    {
                        "trigger2": True,
                        "textfield2": "hello",
                    },
                    {
                        "trigger2": False,
                    },
                ],
            },
            with_report=True,
        )
        self._add_submission_to_session(submission)

        with self.subTest("summary endpoint data"):
            url = reverse("api:submission-summary", kwargs={"uuid": submission.uuid})

            response = self.client.get(url)

            self.assertEqual(response.status_code, status.HTTP_200_OK)
            summary_data = response.json()[0]["data"]

            expected = [
                ("Editgrid with positive conditional visibility", None),
                ("Item 1", None),
                ("Fieldset", None),
                ("Trigger1", True),
                ("Textfield1", "hello"),
                ("Item 2", None),
                ("Fieldset", None),
                ("Trigger1", False),
                ("Editgrid with negative conditional visibility", None),
                ("Item 1", None),
                ("Fieldset", None),
                ("Trigger2", True),
                ("Textfield2", "hello"),
                ("Item 2", None),
                ("Fieldset", None),
                ("Trigger2", False),
            ]
            self.assertEqual(len(summary_data), len(expected))
            for index, (name, value) in enumerate(expected):
                with self.subTest(label=name, expected_value=value):
                    summary_item = summary_data[index]
                    self.assertEqual(summary_item["name"], name)
                    self.assertEqual(summary_item["value"], value)

        with self.subTest("summary pdf generation"):
            html = submission.report.generate_submission_report_pdf()

            self.assertIn("Trigger1", html)
            self.assertIn("Textfield1", html)
            self.assertIn("Trigger2", html)
            self.assertIn("Textfield2", html)

    @tag("gh-7020")
    def test_summary_with_fieldset_items_that_have_conditional_visibility_inside_nested_editgrid(
        self,
    ):
        submission = SubmissionFactory.from_components(
            [
                {
                    "type": "editgrid",
                    "key": "editgrid1",
                    "label": "Editgrid with positive conditional visibility",
                    "groupLabel": "Item",
                    "components": [
                        {
                            "type": "editgrid",
                            "key": "nested_editgrid1",
                            "label": "Nested editgrid with positive conditional visibility",
                            "groupLabel": "Nested item",
                            "components": [
                                {
                                    "type": "fieldset",
                                    "key": "fieldset1",
                                    "label": "Fieldset",
                                    "components": [
                                        {
                                            "type": "checkbox",
                                            "key": "trigger1",
                                            "label": "Trigger1",
                                        },
                                        {
                                            "type": "textfield",
                                            "key": "textfield1",
                                            "label": "Textfield1",
                                            "conditional": {
                                                "eq": True,
                                                "show": True,
                                                "when": "editgrid1.nested_editgrid1.trigger1",
                                            },
                                        },
                                    ],
                                },
                            ],
                        },
                    ],
                },
                {
                    "type": "editgrid",
                    "key": "editgrid2",
                    "label": "Editgrid with negative conditional visibility",
                    "groupLabel": "Item",
                    "components": [
                        {
                            "type": "editgrid",
                            "key": "nested_editgrid2",
                            "label": "Nested editgrid with negative conditional visibility",
                            "groupLabel": "Nested item",
                            "components": [
                                {
                                    "type": "fieldset",
                                    "key": "fieldset2",
                                    "label": "Fieldset",
                                    "components": [
                                        {
                                            "type": "checkbox",
                                            "key": "trigger2",
                                            "label": "Trigger2",
                                        },
                                        {
                                            "type": "textfield",
                                            "key": "textfield2",
                                            "label": "Textfield2",
                                            "conditional": {
                                                "eq": False,
                                                "show": False,
                                                "when": "editgrid2.nested_editgrid2.trigger2",
                                            },
                                        },
                                    ],
                                },
                            ],
                        },
                    ],
                },
            ],
            submitted_data={
                "editgrid1": [
                    {
                        "nested_editgrid1": [
                            {
                                "trigger1": True,
                                "textfield1": "hello",
                            },
                        ]
                    },
                    {
                        "nested_editgrid1": [
                            {
                                "trigger1": False,
                            },
                        ]
                    },
                ],
                "editgrid2": [
                    {
                        "nested_editgrid2": [
                            {
                                "trigger2": True,
                                "textfield2": "hello",
                            },
                        ]
                    },
                    {
                        "nested_editgrid2": [
                            {
                                "trigger2": False,
                            },
                        ]
                    },
                ],
            },
            with_report=True,
        )
        self._add_submission_to_session(submission)

        with self.subTest("summary endpoint data"):
            url = reverse("api:submission-summary", kwargs={"uuid": submission.uuid})

            response = self.client.get(url)

            self.assertEqual(response.status_code, status.HTTP_200_OK)
            summary_data = response.json()[0]["data"]

            expected = [
                ("Editgrid with positive conditional visibility", None),
                ("Item 1", None),
                ("Nested editgrid with positive conditional visibility", None),
                ("Nested item 1", None),
                ("Fieldset", None),
                ("Trigger1", True),
                ("Textfield1", "hello"),
                ("Item 2", None),
                ("Nested editgrid with positive conditional visibility", None),
                ("Nested item 1", None),
                ("Fieldset", None),
                ("Trigger1", False),
                ("Editgrid with negative conditional visibility", None),
                ("Item 1", None),
                ("Nested editgrid with negative conditional visibility", None),
                ("Nested item 1", None),
                ("Fieldset", None),
                ("Trigger2", True),
                ("Textfield2", "hello"),
                ("Item 2", None),
                ("Nested editgrid with negative conditional visibility", None),
                ("Nested item 1", None),
                ("Fieldset", None),
                ("Trigger2", False),
            ]
            self.assertEqual(len(summary_data), len(expected))
            for index, (name, value) in enumerate(expected):
                with self.subTest(label=name, expected_value=value):
                    summary_item = summary_data[index]
                    self.assertEqual(summary_item["name"], name)
                    self.assertEqual(summary_item["value"], value)

        with self.subTest("summary pdf generation"):
            html = submission.report.generate_submission_report_pdf()

            self.assertIn("Trigger1", html)
            self.assertIn("Textfield1", html)
            self.assertIn("Trigger2", html)
            self.assertIn("Textfield2", html)
