from django.test import override_settings

from rest_framework import status
from rest_framework.reverse import reverse
from rest_framework.test import APITestCase

from openforms.accounts.tests.factories import SuperUserFactory, UserFactory
from openforms.forms.tests.factories import (
    FormFactory,
    FormStepFactory,
    FormVariableFactory,
)
from openforms.variables.constants import FormVariableSources


@override_settings(LANGUAGE_CODE="en")
class FormVariableViewsetTest(APITestCase):
    def test_auth_required(self):
        form = FormFactory.create()
        url = reverse(
            "api:form-variables",
            kwargs={"uuid_or_slug": form.uuid},
        )

        response = self.client.get(url)

        self.assertEqual(status.HTTP_401_UNAUTHORIZED, response.status_code)

    def test_staff_required(self):
        # add the permissions to verify we specifically check is_staff
        user = UserFactory.create(
            is_staff=False, user_permissions=["change_form", "view_form"]
        )
        form = FormFactory.create()
        url = reverse(
            "api:form-variables",
            kwargs={"uuid_or_slug": form.uuid},
        )

        self.client.force_authenticate(user=user)
        response = self.client.get(url)

        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

    def test_list_form_variables(self):
        user = SuperUserFactory.create()
        form = FormFactory.create()

        FormVariableFactory.create(form=form, key="vars.1")
        FormVariableFactory.create(form=form, key="vars.2")
        FormVariableFactory.create()  # Not related to the same form!

        self.client.force_authenticate(user)
        response = self.client.get(
            reverse(
                "api:form-variables",
                kwargs={"uuid_or_slug": form.uuid},
            ),
        )

        self.assertEqual(status.HTTP_200_OK, response.status_code)

        response_data = response.json()

        self.assertEqual(2, len(response_data))

        variables_keys = {variable["key"] for variable in response_data}
        self.assertEqual(variables_keys, {"vars.1", "vars.2"})

    def test_list_form_variables_source_filter(self):
        user = SuperUserFactory.create()
        self.client.force_authenticate(user)

        form = FormFactory.create()
        FormStepFactory.create(
            form=form,
            form_definition__configuration={
                "components": [
                    {
                        "type": "textfield",
                        "key": "test",
                        "label": "test",
                    }
                ]
            },
        )
        form_variable1 = FormVariableFactory.create(
            form=form, source=FormVariableSources.user_defined, key="test1"
        )
        form_variable2 = FormVariableFactory.create(
            form=form, source=FormVariableSources.user_defined, key="test2"
        )

        response_user_defined = self.client.get(
            reverse("api:form-variables", kwargs={"uuid_or_slug": form.uuid}),
            {"source": FormVariableSources.user_defined},
        )

        self.assertEqual(status.HTTP_200_OK, response_user_defined.status_code)

        response_data = response_user_defined.json()

        self.assertEqual(2, len(response_data))

        variables_keys = [variable["key"] for variable in response_data]

        self.assertIn(form_variable1.key, variables_keys)
        self.assertIn(form_variable2.key, variables_keys)

        response_component = self.client.get(
            reverse("api:form-variables", kwargs={"uuid_or_slug": form.uuid}),
            {"source": FormVariableSources.component},
        )

        self.assertEqual(status.HTTP_200_OK, response_component.status_code)

        response_data = response_component.json()

        self.assertEqual(1, len(response_data))
        self.assertEqual("test", response_data[0]["key"])

    def test_list_form_variables_invalid_source(self):
        user = SuperUserFactory.create()
        self.client.force_authenticate(user)

        form = FormFactory.create()
        FormVariableFactory.create(form=form, source=FormVariableSources.user_defined)

        response_user_defined = self.client.get(
            reverse("api:form-variables", kwargs={"uuid_or_slug": form.uuid}),
            {"invalid": FormVariableSources.user_defined},
        )

        self.assertEqual(status.HTTP_200_OK, response_user_defined.status_code)

        response_data = response_user_defined.json()

        self.assertEqual(1, len(response_data))
