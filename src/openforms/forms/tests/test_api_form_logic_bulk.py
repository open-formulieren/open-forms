from django.urls import reverse

from rest_framework import status
from rest_framework.test import APITestCase

from openforms.accounts.tests.factories import SuperUserFactory, UserFactory

from .factories import FormFactory, FormLogicFactory


class FormLogicAPITests(APITestCase):
    def test_auth_required(self):
        form = FormFactory.create()
        url = reverse("api:form-logic-rules", kwargs={"uuid_or_slug": form.uuid})

        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_staff_required(self):
        # add the permissions to verify we specifically check is_staff
        user = UserFactory.create(
            is_staff=False, user_permissions=["forms.change_form", "forms.view_form"]
        )
        form = FormFactory.create()
        url = reverse("api:form-logic-rules", kwargs={"uuid_or_slug": form.uuid})
        self.client.force_authenticate(user=user)

        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_list_form_logic(self):
        user = SuperUserFactory.create()
        form1, form2 = FormFactory.create_batch(2)
        FormLogicFactory.create(form=form1)
        FormLogicFactory.create(form=form2)
        self.client.force_authenticate(user)
        url = reverse("api:form-logic-rules", kwargs={"uuid_or_slug": form1.uuid})

        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        response_data = response.json()
        self.assertEqual(len(response_data), 1)

    def test_list_form_logic_with_soft_deleted_form(self):
        user = SuperUserFactory.create()
        form1 = FormFactory.create(deleted_=True)
        FormLogicFactory.create(form=form1)
        self.client.force_authenticate(user)
        url = reverse("api:form-logic-rules", kwargs={"uuid_or_slug": form1.uuid})

        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        response_data = response.json()
        self.assertEqual(len(response_data), 1)
