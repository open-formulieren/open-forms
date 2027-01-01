from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar, Literal, assert_never

import msgspec

from ..base_component import BaseOpenFormsExtensions, Component, SupportedLanguage
from ..templating import TestWithTrace

type SoftRequiredErrorsExtensions = BaseOpenFormsExtensions[Literal["html"]]


class SoftRequiredErrors(Component, tag="softRequiredErrors"):
    hidden: ClassVar[bool] = False
    html: str
    open_forms: SoftRequiredErrorsExtensions | msgspec.UnsetType = msgspec.UNSET

    def render_templates(self, do_render: Callable[[str], str]) -> None:
        pass

    def _test_templates(self, test_with_trace: TestWithTrace) -> None:
        pass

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
                        self.html = translation
                    case _:  # pragma: no cover
                        assert_never(prop)
