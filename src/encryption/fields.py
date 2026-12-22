import json

from django.db import models

from cryptography.fernet import Fernet

KEY = "zUJ8pgsNMyPP5VfbXYwcRO0l3Ong1Jfbn_ggEMFf1s4="


def encrypt(value: str) -> str:
    return Fernet(KEY).encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt(value: str) -> str:
    return Fernet(KEY).decrypt(value.encode("utf-8")).decode("utf-8")


class EncryptedCharField(models.CharField):
    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if value is None:
            return value

        assert isinstance(value, str)
        return encrypt(value)

    def from_db_value(self, value, expression, connection):
        if value is None:
            return value
        assert isinstance(value, str)
        return decrypt(value)


class EncryptedJSONField(models.JSONField):
    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if value is None:
            return value

        value = json.dumps(value, cls=self.encoder)
        assert isinstance(value, str)
        return encrypt(value)

    def from_db_value(self, value, expression, connection):
        if value is None:
            return value

        assert isinstance(value, str)
        decrypted_value = decrypt(value)
        return super().from_db_value(decrypted_value, expression, connection)


# TODO-2301: could we make a generic field/mixin from which other fields can inherit?
#  We need to do some type magic, as encrypted values will be strings, which we can't
#  simply store in an integer field for example.
class EncryptedField(models.Field):
    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if value is None:
            return value

        value = json.dumps(value)
        assert isinstance(value, str)
        return encrypt(value)

    def from_db_value(self, value, expression, connection):
        if value is None:
            return value

        assert isinstance(value, str)
        decrypted_value = decrypt(value)

        # Note: this is implemented as a no-op for fields which do not require it, so
        # we can't call `super` directly here. TODO-2301: do we need to call it at all?
        if hasattr(super(), "from_db_value"):
            return super().from_db_value(decrypted_value, expression, connection)
        else:
            return decrypted_value
