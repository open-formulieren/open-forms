from contextlib import contextmanager
from typing import assert_never
from unittest.mock import patch

from openforms.authentication.fields import BackendChoiceField as AuthBackendChoiceField
from openforms.authentication.registry import Registry as AuthenticationRegistry
from openforms.forms.models import (
    Form,
    FormAuthenticationBackend,
    FormRegistrationBackend,
)
from openforms.payments.fields import PaymentBackendChoiceField
from openforms.payments.registry import Registry as PaymentRegistry
from openforms.plugins.validators import PluginExistsValidator
from openforms.registrations.fields import RegistrationBackendChoiceField
from openforms.registrations.registry import Registry as RegistrationRegistry


@contextmanager
def patch_registry(
    register: AuthenticationRegistry | PaymentRegistry | RegistrationRegistry,
):
    """
    Test helper to install new registries.

    It targets concrete classes and fields rather than being generic, because it's a
    practical tool favouring ease-of-use over purity :-).
    """

    match register:
        case AuthenticationRegistry():
            field = FormAuthenticationBackend._meta.get_field("backend")
            assert isinstance(field, AuthBackendChoiceField)
            serializer_registry_to_patch = (
                "openforms.forms.api.serializers.form.auth_register"
            )
        case PaymentRegistry():
            field = Form._meta.get_field("payment_backend")
            assert isinstance(field, PaymentBackendChoiceField)
            serializer_registry_to_patch = (
                "openforms.forms.api.v3.serializers.payment.register"
            )
        case RegistrationRegistry():
            field = FormRegistrationBackend._meta.get_field("backend")
            assert isinstance(field, RegistrationBackendChoiceField)
            serializer_registry_to_patch = (
                "openforms.forms.api.serializers.form.registration_register"
            )
        case _:  # pragma: no cover
            assert_never(field)

    validators = [
        validator
        for validator in field.validators
        if isinstance(validator, PluginExistsValidator)
    ]
    assert len(validators) == 1, "Expected only one PluginValidator"
    validator = validators[0]

    with (
        patch.object(field, "registry", new=register),
        patch.object(validator, "registry", new=register),
        patch(serializer_registry_to_patch, new=register),
    ):
        yield
