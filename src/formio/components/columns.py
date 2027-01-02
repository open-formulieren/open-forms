from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from ..base_component import Component, FormioStruct, SupportedLanguage
from ..templating import TestWithTrace


class Column(FormioStruct):
    size: Literal[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12] = 6
    size_mobile: Literal[1, 2, 3, 4] = 4
    # added in __init__.py because of circular import challenges
    # components: Sequence[AnyComponent]


class Columns(Component, tag="columns"):
    clear_on_hide: bool = True
    # added in __init__.py because of circular import challenges
    # columns: Sequence[Column]
    hidden: bool = False

    def render_templates(self, do_render: Callable[[str], str]) -> None:
        pass

    def _test_templates(self, test_with_trace: TestWithTrace) -> None:
        pass

    def localize(self, language_code: SupportedLanguage, enabled: bool) -> None:
        pass
