from modeltranslation.translator import TranslationOptions, register

from .models import EmailConfig


@register(EmailConfig)
class EmailConfigTranslationOptions(TranslationOptions):
    fields = (
        "subject",
        "payment_subject",
        "content_html",
        "content_text",
    )

    fallback_undefined = {
        "subject": "",
        "payment_subject": "",
        "content_html": "",
        "content_text": "",
    }
