from collections.abc import Iterable
from typing import Any

from django.utils.translation import gettext as _

from privates.test import temp_private_root

from formio import ComponentDict, convert_component
from openforms.submissions.models import Submission
from openforms.submissions.rendering import Renderer, RenderModes
from openforms.submissions.tests.factories import (
    SubmissionFactory,
    SubmissionFileAttachmentFactory,
)

from ...rendering.nodes import ComponentNode
from ...typing import Component
from ...utils import iter_components
from .mixins import BaseFormatterTestCase
from .utils import load_json

NON_PRINTABLE_COMPONENT_TYPES = ("content", "columns", "fieldset")


def filter_printable(components: Iterable[Component]) -> Iterable[Component]:
    return filter(lambda c: c["type"] not in NON_PRINTABLE_COMPONENT_TYPES, components)


def _get_printable_data(submission: Submission) -> list[tuple[str, Any]]:
    printable_data: list[tuple[str, Any]] = []
    state = submission.variables_state
    data = state.get_data()
    renderer = Renderer(submission, mode=RenderModes.summary, as_html=False)

    for _component in filter_printable(submission.form.iter_components(recursive=True)):
        component = ComponentDict(**_component)
        component_node = ComponentNode.build_node(
            step_data=data, component=convert_component(component), renderer=renderer
        )

        key = component["key"]
        value = component_node.display_value
        label = str(component.get("label", key))
        printable_data.append((label, value))

    return printable_data


@temp_private_root()
class KitchensinkFormatterTestCase(BaseFormatterTestCase):
    def test_kitchensink_formio(self):
        self.run_kitchensink_test("kitchensink_data", "kitchensink_printable_text")

    def test_kitchensink_formio_with_hidden(self):
        # when hidden fields are submitted with their defaults
        self.run_kitchensink_test(
            "kitchensink_data_with_hidden", "kitchensink_printable_text_with_hidden"
        )

    def run_kitchensink_test(self, name_data, name_printable):
        configuration = load_json("kitchensink_components.json")
        assert isinstance(configuration, dict)
        data = load_json(f"{name_data}.json")
        assert isinstance(data, dict)
        text_printed = load_json(f"{name_printable}.json")
        assert isinstance(text_printed, dict)

        # for sanity
        self.assertFlatConfiguration(configuration)

        # upfix some bugs/issues:

        # empty map should send no coordinates
        # TODO update data fixture when #1346 is fixed
        data["mapPointEmpty"] = {}
        data["mapPointHidden"] = {}
        data["mapLineStringEmpty"] = {}
        data["mapLineStringHidden"] = {}
        data["mapPolygonEmpty"] = {}
        data["mapPolygonHidden"] = {}

        # translated string
        assert "Signature" in text_printed
        text_printed["Signature"] = _("signature added")

        expected_labels = {
            c["label"] for c in filter_printable(iter_components(configuration))
        }
        expected_keys = {
            c["key"] for c in filter_printable(iter_components(configuration))
        }

        expected_keys.remove("numberEmpty")
        expected_keys.remove("currencyEmpty")

        # self.assertEqual(set(text_printed.keys()), expected_labels)
        # self.assertEqual(set(data.keys()), expected_keys)

        submission = SubmissionFactory.from_components(
            configuration["components"],  # pyright: ignore[reportArgumentType]
            submitted_data=data,
            completed=True,
        )
        submission_step = submission.submissionstep_set.get()

        # these must match the components
        self.assertComponentKeyExists(configuration, "file")
        SubmissionFileAttachmentFactory.create(
            submission_variable__key="file",
            file_name="blank.doc",
            original_name="blank.doc",
            submission_step=submission_step,
        )
        self.assertComponentKeyExists(configuration, "fileUploadMulti")
        SubmissionFileAttachmentFactory.create(
            submission_variable__key="fileUploadMulti",
            file_name="blank.doc",
            original_name="blank.doc",
            submission_step=submission_step,
        )
        SubmissionFileAttachmentFactory.create(
            submission_variable__key="fileUploadMulti",
            file_name="dummy.doc",
            original_name="dummy.doc",
            submission_step=submission_step,
        )

        printable_data = _get_printable_data(submission)

        # check if we have something for all components
        self.assertEqual({d[0] for d in printable_data}, expected_labels)

        text_values = dict(printable_data)

        for label, value in text_printed.items():
            with self.subTest(f"{label} -> '{value}'"):
                self.assertEqual(value, text_values[label])
