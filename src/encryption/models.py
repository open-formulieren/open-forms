from django.db import models

from .fields import EncryptedCharField, EncryptedJSONField


class TestModel(models.Model):
    bsn = EncryptedCharField(
        verbose_name="bsn",
        help_text="Identifier of a person.",
        # TODO-2301: not sure if relevant for us right now, but the max-length validator
        #  (and also all other checks) should work on the decrypted value...
        max_length=250,
    )

    data = EncryptedJSONField(
        verbose_name="data",
        blank=True,
        null=True,
    )

    def __str__(self):
        return "TestModel"
