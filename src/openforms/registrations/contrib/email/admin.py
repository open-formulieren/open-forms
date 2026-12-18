from django.contrib import admin

from modeltranslation.admin import TranslationAdmin
from solo.admin import SingletonModelAdmin

from .models import EmailConfig


@admin.register(EmailConfig)
class EmailConfigAdmin(TranslationAdmin, SingletonModelAdmin):  # pyright:ignore[reportIncompatibleMethodOverride]
    pass
