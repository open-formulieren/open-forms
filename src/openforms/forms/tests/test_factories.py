from django.test import SimpleTestCase, TestCase

from unittest_parametrize import ParametrizedTestCase, parametrize

from ..models import FormRegistrationBackend
from .factories import FormDefinitionFactory, FormFactory, FormStepFactory


class FormFactoryTests(TestCase):
    def test_registration_backend_creates_a_config(self):
        form = FormFactory.create(registration_backend="demo")
        self.assertEqual(form.registration_backends.count(), 1)
        self.assertTrue(FormRegistrationBackend.objects.get(form=form, backend="demo"))

    def test_registration_backend_options_get_passed(self):
        form = FormFactory.create(
            registration_backend="email",
            registration_backend_options={"to_emails": ["me@example.com"]},
        )
        self.assertEqual(form.registration_backends.count(), 1)
        backend = FormRegistrationBackend.objects.get(form=form, backend="email")
        self.assertEqual(backend.options, {"to_emails": ["me@example.com"]})

    def test_registration_backend_options_get_passed_through_subfactories(self):
        form = FormStepFactory.create(
            form__registration_backend="email",
            form__registration_backend_options={"to_emails": ["me@example.com"]},
        ).form

        self.assertEqual(form.registration_backends.count(), 1)
        backend = FormRegistrationBackend.objects.get(form=form, backend="email")
        self.assertEqual(backend.options, {"to_emails": ["me@example.com"]})


class FormDefinitionFactoryTests(ParametrizedTestCase, SimpleTestCase):
    @parametrize(
        ("configuration",),
        [
            {"components": {}},
            {"components": None},
            {"components": [{}]},
            {"components": [{"type": "unknown"}]},
            {
                "components": [
                    {
                        "type": "textfield",
                        "key": "textfield",
                        # missing label
                    }
                ]
            },
            # component keys duplicated
            {
                "components": [
                    {
                        "type": "textfield",
                        "key": "textfield",
                        "label": "textfield",
                    },
                    {
                        "type": "textfield",
                        "key": "textfield",
                        "label": "textfield",
                    },
                ]
            },
        ],
    )
    def test_it_raises_for_invalid_formio_configurations(self, configuration):
        with self.assertRaises(ValueError):
            FormDefinitionFactory.build(configuration=configuration)
