from collections.abc import Sequence

from django.core.files.base import ContentFile

from pypdf import PageObject, PdfReader


def get_pdf_pages(content: ContentFile) -> Sequence[PageObject]:
    content.seek(0)
    reader = PdfReader(content)
    return reader.pages


def extract_pdf_text(content: ContentFile) -> str:
    content.seek(0)
    reader = PdfReader(content)

    return "".join(page.extract_text().replace("\n", " ") for page in reader.pages)
