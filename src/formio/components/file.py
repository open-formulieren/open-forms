from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Annotated, Literal, assert_never

import msgspec
from msgspec import Meta

from ..base_component import (
    BaseOpenFormsExtensions,
    Component,
    Conditional,
    Errors,
    FAQItem,
    FormioStruct,
    SupportedLanguage,
    TranslatedErrors,
)
from ..templating import TestWithTrace
from ..typing import ComponentValue, Value

type MimeType = Annotated[str, Meta(pattern=r"(\w+/[\w.*\-_]+)|(\*)")]

type FileValidatorKeys = Literal["required"]


class ResizeOptions(FormioStruct):
    apply: bool = False
    height: int | msgspec.UnsetType = msgspec.UNSET
    width: int | msgspec.UnsetType = msgspec.UNSET


class ImageOptions(FormioStruct):
    resize: ResizeOptions | msgspec.UnsetType = msgspec.UNSET


type FileTranslatableProperties = Literal["label", "description", "tooltip"]


class FileExtensions(BaseOpenFormsExtensions[FileTranslatableProperties]):
    use_config_filetypes: bool = False
    soft_required: bool = False
    image: ImageOptions | msgspec.UnsetType = msgspec.UNSET


class FileValidate(FormioStruct):
    required: bool = False
    max_length: int | None = 1  # mimicks old default of ``multiple = False``


class FileOptions(FormioStruct):
    allowed_types_labels: Sequence[str] = []
    name: str = ""
    type: Sequence[MimeType]


class LegacyFileRegistrationDocumentType(FormioStruct, frozen=True):
    description: str = ""


class LegacyFileRegistration(FormioStruct):
    document_type: LegacyFileRegistrationDocumentType = (
        LegacyFileRegistrationDocumentType()
    )
    bronorganisatie: str = ""
    doc_vertrouwelijkheidaanduiding: str = ""
    titel: str = ""


class File(Component, tag="file"):
    clear_on_hide: bool = True
    conditional: Conditional | msgspec.UnsetType = msgspec.UNSET
    description: str = ""
    errors: Errors[FileValidatorKeys] | msgspec.UnsetType = msgspec.UNSET
    faq_items: Sequence[FAQItem] = []
    file: FileOptions
    file_max_size: str = ""  # e.g. 10MB
    hidden: bool = False
    is_sensitive_data: bool = True
    label: str
    open_forms: FileExtensions | msgspec.UnsetType = msgspec.UNSET
    registration: LegacyFileRegistration | msgspec.UnsetType = msgspec.UNSET
    """
    Legacy file registration options.

    Deprecated, only exists for import conversion.
    """
    show_in_email: bool = False
    show_in_pdf: bool = msgspec.field(name="showInPDF", default=True)
    show_in_summary: bool = True
    tooltip: str = ""
    translated_errors: TranslatedErrors[FileValidatorKeys] | msgspec.UnsetType = (
        msgspec.UNSET
    )
    validate: FileValidate = msgspec.field(default_factory=FileValidate)

    @property
    def multiple(self) -> bool:
        max_length = self.validate.max_length
        return max_length is None or max_length > 1

    def render_templates(self, do_render: Callable[[str], str]) -> None:
        self.label = do_render(self.label)
        self.description = do_render(self.description)
        self.tooltip = do_render(self.tooltip)

    def _test_templates(self, test_with_trace: TestWithTrace) -> None:
        test_with_trace(self.label, attribute="label")
        test_with_trace(self.description, attribute="description")
        test_with_trace(self.tooltip, attribute="tooltip")

    def matches_value(self, *, reference: Value, own: ComponentValue) -> bool:
        # legacy situation - empty file uploads fiels have an empty array as value,
        # and the reference value being the empty string is how formio.js works (and
        # how our renderer still treats it). This can be refactored, but must be done
        # everywhere all at once, and import conversion/data migrations are relevant.
        return reference == "" and own == []

    def localize(self, language_code: SupportedLanguage, enabled: bool) -> None:
        """
        Apply the translations for the requested language code to the component.
        """
        if extensions := self.open_forms:
            for prop, translation in extensions.iter_translations(
                language_code, enabled
            ):
                match prop:
                    case "label":
                        self.label = translation
                    case "description":
                        self.description = translation
                    case "tooltip":
                        self.tooltip = translation
                    case _:  # pragma: no cover
                        assert_never(prop)

        for item in self.faq_items:
            item.localize(language_code, enabled)
