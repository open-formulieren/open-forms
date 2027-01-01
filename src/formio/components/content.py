from __future__ import annotations

from collections.abc import Callable
from typing import Literal, assert_never

import msgspec

from ..base_component import (
    BaseOpenFormsExtensions,
    Component,
    Conditional,
    SupportedLanguage,
)
from ..templating import TestWithTrace

type ContentTranslatableProperties = Literal["html"]

ContentExtensions = BaseOpenFormsExtensions[ContentTranslatableProperties]


class ContentHTML(str):
    post_processing_done: bool = False
    """
    Marker that indicates whether the HTML was CSP/nh3 post-processed.
    """


class Content(Component, tag="content"):
    conditional: Conditional | msgspec.UnsetType = msgspec.UNSET
    custom_class: (
        Literal["", "error", "success", "info", "warning"] | msgspec.UnsetType
    ) = msgspec.UNSET
    hidden: bool = False
    html: ContentHTML
    open_forms: ContentExtensions | msgspec.UnsetType = msgspec.UNSET
    show_in_email: bool = False
    show_in_pdf: bool = msgspec.field(name="showInPDF", default=True)
    show_in_summary: bool = False

    def render_templates(self, do_render: Callable[[str], str]) -> None:
        self.html = ContentHTML(do_render(self.html))

    def _test_templates(self, test_with_trace: TestWithTrace) -> None:
        test_with_trace(self.html, attribute="html")

    def localize(self, language_code: SupportedLanguage, enabled: bool) -> None:
        """
        Apply the translations for the requested language code to the component.
        """
        if extensions := self.open_forms:
            for prop, translation in extensions.iter_translations(
                language_code, enabled
            ):
                match prop:
                    case "html":
                        self.html = ContentHTML(translation)
                    case _:  # pragma: no cover
                        assert_never(prop)
