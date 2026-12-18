from collections.abc import Callable
from functools import partial

from django.template.loader import render_to_string
from django.utils.functional import Promise, lazystr

from openforms.translations.utils import ensure_default_language


def get_default(value) -> str:
    return str(value)


def runtime_gettext(literal: Promise) -> Callable[[], str]:
    """
    Generate a callable for migration defaults resolving to a translated literal.

    When using literal :func:`gettext` or :func:`gettext_lazy` default values in
    migrations, the defaults are evaluated and frozen in the migration files.

    By using a callable, we can defer this, see
    https://docs.djangoproject.com/en/4.2/topics/migrations/#serializing-values
    """
    func = partial(get_default, literal)
    return func


@ensure_default_language()
def lazy_render(template_name: str) -> Promise:
    return lazystr(render_to_string(template_name).strip())
