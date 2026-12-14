from djangorestframework_camel_case.parser import CamelCaseJSONParser
from djangorestframework_camel_case.render import CamelCaseJSONRenderer

from .drf_camel_case import FormCamelCaseMixin


class FormVariableJSONRenderer(CamelCaseJSONRenderer):
    # The field initial_value needs to be ignored, to prevent accidental uppercase to lowercase changes.
    # See github issue https://github.com/open-formulieren/open-forms/issues/4810
    json_underscoreize = {
        "ignore_fields": (
            "body",
            "headers",
            "initial_value",
            "mapping_expression",
            "query_params",
        )
    }


class IgnoreConfigurationFieldCamelCaseJSONRenderer(CamelCaseJSONRenderer):
    # This is needed for fields in the JSON configuration that have an underscore
    # For example: time_24hr in the date component. See github issue
    # https://github.com/open-formulieren/open-forms/issues/1255
    json_underscoreize = {"ignore_fields": ("configuration",)}


class FormCamelCaseJSONParser(FormCamelCaseMixin, CamelCaseJSONParser):
    """
    Parser for Form resource.

    A camelcase JSON parser subclass to deal with registration-backend specific keys
    that should not be converted from camelCase to snake_case. Rather than using the
    "global" ``ignore_fields`` option, we defer to the registration backend plugin
    to re-instate the keys that should not have been converted, which allows for
    more context.
    """

    pass


class FormJSONSchemaRenderer(CamelCaseJSONRenderer):
    # To ensure custom snake-case properties do not get converted to camel case, we
    # ignore the properties when rendering the response.
    json_underscoreize = {"ignore_fields": ("properties",)}
