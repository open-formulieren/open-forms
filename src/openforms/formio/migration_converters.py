"""
Expose a centralized registry of migration converters.

This registry is used by the data migrations *and* form import. It guarantees that
component definitions are rewritten to be compatible with the current code.
"""

import json
from datetime import date, datetime, time
from typing import Protocol, cast  # noqa: TID251

import structlog
from glom import assign, glom

from formio import (
    Checkbox,
    Columns,
    ComponentDict,
    CosignV1,
    Currency,
    FormioConfig,
    Number,
    SoftRequiredErrors,
    to_python,
)
from formio.components import EditGrid
from of_datetime_utils import datetime_in_amsterdam
from openforms.formio.constants import DataSrcOptions
from openforms.formio.typing import ColumnsComponent, FileComponent, FormioConfiguration

from .service import get_component_empty_value
from .typing import AddressNLComponent, MapComponent

logger = structlog.stdlib.get_logger(__name__)


class ComponentConverter(Protocol):
    def __call__(self, component: ComponentDict) -> bool:
        """
        Mutate a component in place.

        The component is guaranteed to have the 'expected' literal ``component["key"]``
        value because you bind it in ``CONVERTERS`` to this particular formio component
        type.

        :return: True if the component was modified, False if not, so that data
          migrations know whether a DB record needs to be updated or not.
        """
        ...


def move_time_validators(component: ComponentDict) -> bool:
    has_min_time = "minTime" in component
    has_max_time = "maxTime" in component
    if not (has_min_time or has_max_time):
        return False

    min_time = component.get("minTime")
    max_time = component.get("maxTime")

    component.setdefault("validate", {})
    if has_min_time:
        component["validate"]["minTime"] = min_time  # type: ignore
        del component["minTime"]

    if has_max_time:
        component["validate"]["maxTime"] = max_time  # type: ignore
        del component["maxTime"]

    return True


def fix_min_max_time_default_values(component: ComponentDict) -> bool:
    if "validate" not in component:
        return False

    validate = component["validate"]
    if validate.get("minTime") == "":
        component["validate"]["minTime"] = None  # type: ignore

    if validate.get("maxTime") == "":
        component["validate"]["maxTime"] = None  # type: ignore

    return True


def alter_prefill_default_values(component: ComponentDict) -> bool:
    """A converter that replaces ``prefill`` dict values from ``None`` to an empty string."""
    if not (prefill := component.get("prefill") or {}):
        return False

    altered = False
    unset = object()

    prefill_plugin = prefill.get("plugin", unset)
    if prefill_plugin is None:
        component["prefill"]["plugin"] = ""
        altered = True

    prefill_attribute = prefill.get("attribute", unset)
    if prefill_attribute is None:
        component["prefill"]["attribute"] = ""
        altered = True

    return altered


def set_openforms_datasrc(component: ComponentDict) -> bool:
    # if a dataSrc is specified, there is nothing to do
    if glom(component, "openForms.dataSrc", default=None):
        return False
    assign(component, "openForms.dataSrc", val=DataSrcOptions.manual, missing=dict)
    return True


def fix_column_sizes(component: ComponentDict) -> bool:
    component = cast(ColumnsComponent, component)

    changed = False
    for column in component.get("columns", []):
        size = column.get("size", "6")
        size_mobile = column.get("sizeMobile")

        size_ok = isinstance(size, int)
        size_mobile_ok = size_mobile is None or isinstance(size_mobile, int)

        if size_ok and size_mobile_ok:
            continue

        changed = True
        if not size_ok:
            try:
                column["size"] = int(size)
            except (TypeError, ValueError):
                column["size"] = 6

        if not size_mobile_ok:
            try:
                column["sizeMobile"] = int(size_mobile)
            except (TypeError, ValueError):
                column["sizeMobile"] = 4

    return changed


def fix_file_default_value(component: ComponentDict) -> bool:
    component = cast(FileComponent, component)

    if "defaultValue" not in component:
        return False

    default_value = component["defaultValue"]
    del component["defaultValue"]

    empty_value = get_component_empty_value(component)

    match default_value:
        case list() if None in default_value:
            component["defaultValue"] = empty_value
            return True
        case None:
            component["defaultValue"] = empty_value
            return True
        case _:
            component["defaultValue"] = default_value
            return False


def ensure_extra_zip_mimetypes_exist_in_file_type(component: ComponentDict) -> bool:
    component = cast(FileComponent, component)
    if not (file_type := glom(component, "file.type", default=None)):
        return False

    needed_mime_types = ("application/x-zip-compressed", "application/zip-compressed")

    def add_if_missing(current_list: list[str]):
        for item in needed_mime_types:
            if item not in current_list:
                current_list.append(item)

    if "application/zip" not in file_type:
        return False

    # file type
    add_if_missing(file_type)
    assign(component, "file.type", file_type)
    return True


def ensure_licensplate_validate_pattern(component: ComponentDict) -> bool:
    # assume that it's the correct pattern if it's set
    if "validate" in component and "pattern" in component["validate"]:
        return False

    component.setdefault("validate", {})
    component["validate"]["pattern"] = (
        r"^[a-zA-Z0-9]{1,3}\-[a-zA-Z0-9]{1,3}\-[a-zA-Z0-9]{1,3}$"  # type: ignore
    )
    return True


def ensure_postcode_validate_pattern(component: ComponentDict) -> bool:
    # assume that it's the correct pattern if it's set
    if "validate" in component and "pattern" in component["validate"]:
        return False

    component.setdefault("validate", {})
    component["validate"]["pattern"] = (
        r"^[1-9][0-9]{3} ?(?!sa|sd|ss|SA|SD|SS)[a-zA-Z]{2}$"  # type: ignore
    )
    return True


def fix_empty_validate_lengths(component: ComponentDict) -> bool:
    if not (validate := component.get("validate")):
        return False

    changed = False
    for key in ("minLength", "maxLength", "min", "max", "minWords", "maxWords"):
        if key in validate and validate[key] == "":  # type: ignore
            changed = True
            del validate[key]  # type: ignore

    return changed


def fix_multiple_empty_default_value(component: ComponentDict) -> bool:
    # GH-4084
    if not component.get("multiple", False):
        return False

    default_value = component.get("defaultValue")
    if default_value == [""]:
        component["defaultValue"] = []
        return True

    return False


def set_datatype_string(component: ComponentDict):
    # https://github.com/open-formulieren/open-forms/issues/4772
    if component.get("dataType") != "string":
        component["dataType"] = "string"
        return True
    return False


def convert_simple_conditionals(configuration: FormioConfiguration) -> bool:
    config_modified = False

    config = FormioConfig(name="<converter>", components=configuration["components"])
    for component in config:
        if isinstance(
            component, Columns | SoftRequiredErrors | CosignV1 | EditGrid
        ) or not (conditional := component.conditional):
            continue
        if not (comparison_component_key := conditional.when):
            continue

        if comparison_component_key not in config:
            logger.warning(
                "component_not_found",
                key=comparison_component_key,
                configuration=configuration,
            )
            continue

        comparison_component = config[comparison_component_key]
        if (eq := conditional.eq) is None:
            continue

        match comparison_component:
            case Number() | Currency() if isinstance(eq, str):
                conditional.eq = json.loads(eq)
                config_modified = True
            case Checkbox() if isinstance(eq, str):
                boolish_map = {"true": True, "false": False}
                conditional.eq = boolish_map.get(eq, False)
                config_modified = True

    # serialize back down
    if config_modified:
        configuration["components"] = to_python(config.components)

    return config_modified


def remove_empty_conditional_values(component: ComponentDict) -> bool:
    config_modified = False

    if (conditional := component.get("conditional")) is None:
        return False

    known_keys = {"eq", "when", "show"}
    for known_key in known_keys:
        if not (known_key in conditional and conditional[known_key] == ""):
            continue
        elif known_key == "eq" and all(
            conditional.get(key) is not None for key in known_keys - {"eq"}
        ):
            continue

        conditional.pop(known_key)
        config_modified = True

    return config_modified


def ensure_addressnl_has_deriveAddress(component: ComponentDict) -> bool:
    component = cast(AddressNLComponent, component)

    if "deriveAddress" in component:
        return False

    component.setdefault("deriveAddress", False)
    return True


def ensure_map_has_interactions(component: ComponentDict) -> bool:
    component = cast(MapComponent, component)

    if "interactions" in component:
        return False

    component.setdefault(
        "interactions",
        {
            "marker": True,
            "polygon": False,
            "polyline": False,
        },
    )
    return True


def rename_identifier_role_authorizee(component: ComponentDict) -> bool:
    if not (prefill := component.get("prefill")):
        return False
    if prefill.get("identifierRole") != "authorised_person":
        return False
    prefill["identifierRole"] = "authorizee"
    return True


def fix_empty_default_value(component: ComponentDict) -> bool:
    if "defaultValue" not in component:
        return False

    multiple = component.get("multiple", False)
    changed = False
    if component["defaultValue"] is None:
        del component["defaultValue"]
        if multiple:
            component["defaultValue"] = []

        component["defaultValue"] = get_component_empty_value(component)
        changed = True

    elif multiple:
        if not isinstance(component["defaultValue"], list):
            component["defaultValue"] = []
            changed = True
        for index, value in enumerate(component["defaultValue"]):
            if value is None:
                component["defaultValue"][index] = ""
                changed = True

    return changed


def fix_empty_date_datetime_or_time_default_value(component: ComponentDict) -> bool:
    if "defaultValue" not in component:
        return False

    changed = False
    match component:
        # ensure each item in the list has the proper data type
        case {"multiple": True, "defaultValue": list(values)}:
            for index, value in enumerate(values):
                assert isinstance(component["defaultValue"], list)
                if value == "":
                    component["defaultValue"][index] = None
                    changed = True

        # not a list, but multiple -> normalize to empty list
        case {"multiple": True, "defaultValue": _}:
            changed = True
            component["defaultValue"] = []

        # before 4.1, the empty string was the empty value, we need to correct that now
        # to None
        case {"defaultValue": ""}:
            component["defaultValue"] = None
            changed = True
        case _:
            pass

    return changed


def replace_empty_datepicker_properties(component: ComponentDict) -> bool:
    config_modified = False

    date_picker_config = component.get("datePicker") or {}
    if "minDate" not in date_picker_config and "maxDate" not in date_picker_config:
        return False

    for property in ("minDate", "maxDate"):
        value = date_picker_config.get(property)

        if not (value == ""):
            continue

        date_picker_config[property] = None
        config_modified = True

    return config_modified


def empty_errors_property(component: ComponentDict) -> bool:
    if "errors" not in component:
        return False

    errors = component["errors"]
    if type(errors) is not dict or len(component["errors"]) > 0:
        component["errors"] = {}
        return True

    return False


def remove_default_value_translation(component: ComponentDict) -> bool:
    config_modified = False

    translations = (component.get("openForms") or {}).get("translations", {})
    if not translations:
        return False

    for _, properties in translations.items():
        if "defaultValue" not in properties:
            continue

        properties.pop("defaultValue")
        config_modified = True

    return config_modified


def remove_unused_error_keys(component: ComponentDict) -> bool:
    config_modified = False

    error_translations = component.get("translatedErrors", {})
    if not error_translations:
        return False

    for _, properties in error_translations.items():
        for property in ("maxLength", "pattern"):
            if property not in properties:
                continue

            properties.pop(property)
            config_modified = True

    return config_modified


def remove_empty_min_max_validation_spec(component: ComponentDict) -> bool:
    if not (extensions := component.get("openForms")):
        return False

    changed = False
    for key in ("minDate", "maxDate"):
        if key not in extensions:
            continue

        if "mode" not in extensions[key]:
            changed = True
            del component["openForms"][key]

    return changed


def normalize_date_default_value(component: ComponentDict) -> bool:
    if not (default_value := component.get("defaultValue")):
        return False

    def normalize(value):
        if not value:
            return None

        # if we can parse it as a date, it's already in the right format
        try:
            date.fromisoformat(value)
            return value
        except ValueError:
            pass

        # it could be a datetime
        try:
            dt = datetime.fromisoformat(value)
        except ValueError:
            # no idea what it is -> just pass it through, we can't guess at this point,
            # it's going to cause runtime errors anyway
            return value

        local_date = datetime_in_amsterdam(dt).date()
        return local_date.isoformat()

    _list_initially = isinstance(default_value, list)
    _values = [default_value] if not _list_initially else default_value
    _normalized = [normalize(value) for value in _values]
    changed = _normalized != _values
    component["defaultValue"] = _normalized if _list_initially else _normalized[0]
    return changed


def normalize_time_default_value(component: ComponentDict):
    if not (default_value := component.get("defaultValue")):
        return False

    def normalize(value):
        if not value:
            return None
        # tzinfo is deliberately discarded - our frontend does not emit that anywhere
        return time.fromisoformat(value).isoformat()

    _list_initially = isinstance(default_value, list)
    _values = [default_value] if not _list_initially else default_value
    _normalized = [normalize(value) for value in _values]
    changed = _normalized != _values
    component["defaultValue"] = _normalized if _list_initially else _normalized[0]
    return changed


def move_renamed_formio_properties(component: FileComponent) -> bool:
    """
    Move the renamed (deprecated) properties from #3627.

    * ``file.multiple`` is removed (no replacement necessary)
    * ``file.filePattern`` is removed (no replacement necessary)
    * ``file.useConfigFiletypes`` is moved to ``file.openForms.useConfigFiletypes``
    * ``file.of.image`` is moved to ``file.openForms.image``
    * ``file.maxNumberOfFiles`` is moved to ``file.validate.maxLength``, and depends on
      the value of ``file.multiple``
    """
    changed: bool = False

    component.setdefault("openForms", {})
    open_forms = component["openForms"]

    # move the of.image into openForms.image, if it's set
    if not open_forms.get("image") and (of := component.get("of")):
        image = of.get("image") or {}
        if image:
            open_forms["image"] = image
            changed = True

    # move useConfigFiletypes from root to openForms if it's present
    if "useConfigFiletypes" in component and "useConfigFiletypes" not in open_forms:
        open_forms["useConfigFiletypes"] = component["useConfigFiletypes"]
        changed = True

    max_number_of_files: int | None = component.get("maxNumberOfFiles")
    multiple: bool = component.get("multiple", False)
    component.setdefault("validate", {})
    validate = component["validate"]

    if "maxLength" not in validate:
        changed = True
        match multiple:
            case False:
                validate["maxLength"] = 1
            case True:
                validate["maxLength"] = max_number_of_files
    return changed


DEFINITION_CONVERTERS = [
    convert_simple_conditionals,
]


CONVERTERS: dict[str, dict[str, ComponentConverter]] = {
    # Input components
    "textfield": {
        "alter_prefill_default_values": alter_prefill_default_values,
        "fix_empty_validate_lengths": fix_empty_validate_lengths,
        "rename_identifier_role_authorizee": rename_identifier_role_authorizee,
        "fix_empty_default_value": fix_empty_default_value,
        "remove_empty_conditional_values": remove_empty_conditional_values,
        "empty_errors_property": empty_errors_property,
        "remove_default_value_translation": remove_default_value_translation,
    },
    "email": {
        "fix_empty_validate_lengths": fix_empty_validate_lengths,
        "fix_empty_default_value": fix_empty_default_value,
        "remove_empty_conditional_values": remove_empty_conditional_values,
        "empty_errors_property": empty_errors_property,
        "remove_unused_error_keys": remove_unused_error_keys,
    },
    "date": {
        "alter_prefill_default_values": alter_prefill_default_values,
        "fix_empty_default_value": fix_empty_date_datetime_or_time_default_value,
        "rename_identifier_role_authorizee": rename_identifier_role_authorizee,
        "remove_empty_conditional_values": remove_empty_conditional_values,
        "replace_empty_datepicker_properties": replace_empty_datepicker_properties,
        "remove_empty_min_max_validation_spec": remove_empty_min_max_validation_spec,
        "normalize_date_default_value": normalize_date_default_value,
    },
    "datetime": {
        "alter_prefill_default_values": alter_prefill_default_values,
        "fix_empty_default_value": fix_empty_date_datetime_or_time_default_value,
        "rename_identifier_role_authorizee": rename_identifier_role_authorizee,
        "replace_empty_datepicker_properties": replace_empty_datepicker_properties,
        "remove_empty_min_max_validation_spec": remove_empty_min_max_validation_spec,
    },
    "time": {
        "move_time_validators": move_time_validators,
        "fix_empty_default_value": fix_empty_date_datetime_or_time_default_value,
        "remove_empty_conditional_values": remove_empty_conditional_values,
        "fix_min_max_time_default_values": fix_min_max_time_default_values,
        "normalize_time_default_value": normalize_time_default_value,
    },
    "phoneNumber": {
        "fix_empty_validate_lengths": fix_empty_validate_lengths,
        "fix_empty_default_value": fix_empty_default_value,
        "remove_empty_conditional_values": remove_empty_conditional_values,
        "empty_errors_property": empty_errors_property,
    },
    "postcode": {
        "alter_prefill_default_values": alter_prefill_default_values,
        "ensure_validate_pattern": ensure_postcode_validate_pattern,
        "fix_empty_validate_lengths": fix_empty_validate_lengths,
        "rename_identifier_role_authorizee": rename_identifier_role_authorizee,
        "fix_empty_default_value": fix_empty_default_value,
        "remove_empty_conditional_values": remove_empty_conditional_values,
        "empty_errors_property": empty_errors_property,
    },
    "file": {
        "fix_default_value": fix_file_default_value,
        "ensure_extra_zip_mimetypes_exist_in_file_type": ensure_extra_zip_mimetypes_exist_in_file_type,
        "remove_empty_conditional_values": remove_empty_conditional_values,
        "move_renamed_formio_properties": move_renamed_formio_properties,  # pyright: ignore[reportAssignmentType]
    },
    "textarea": {
        "fix_empty_validate_lengths": fix_empty_validate_lengths,
        "fix_empty_default_value": fix_empty_default_value,
        "remove_empty_conditional_values": remove_empty_conditional_values,
    },
    "map": {
        "ensure_map_has_interactions": ensure_map_has_interactions,
    },
    "number": {
        "fix_empty_validate_lengths": fix_empty_validate_lengths,
        "remove_empty_conditional_values": remove_empty_conditional_values,
    },
    "select": {
        "set_openforms_datasrc": set_openforms_datasrc,
        "fix_multiple_empty_default_value": fix_multiple_empty_default_value,
        "set_datatype_string": set_datatype_string,
        "fix_empty_default_value": fix_empty_default_value,
        "remove_empty_conditional_values": remove_empty_conditional_values,
        "remove_unused_error_keys": remove_unused_error_keys,
    },
    "selectboxes": {
        "set_openforms_datasrc": set_openforms_datasrc,
        "remove_empty_conditional_values": remove_empty_conditional_values,
        "empty_errors_property": empty_errors_property,
    },
    "currency": {
        "fix_empty_validate_lengths": fix_empty_validate_lengths,
    },
    "radio": {
        "set_openforms_datasrc": set_openforms_datasrc,
        "fix_empty_default_value": fix_empty_default_value,
        "remove_empty_conditional_values": remove_empty_conditional_values,
        "remove_unused_error_keys": remove_unused_error_keys,
    },
    "checkbox": {
        "fix_empty_default_value": fix_empty_default_value,
        "remove_unused_error_keys": remove_unused_error_keys,
    },
    # Special components
    "iban": {
        "fix_empty_validate_lengths": fix_empty_validate_lengths,
        "fix_empty_default_value": fix_empty_default_value,
        "remove_empty_conditional_values": remove_empty_conditional_values,
    },
    "licenseplate": {
        "ensure_validate_pattern": ensure_licensplate_validate_pattern,
        "fix_empty_validate_lengths": fix_empty_validate_lengths,
        "fix_empty_default_value": fix_empty_default_value,
        "remove_empty_conditional_values": remove_empty_conditional_values,
        "empty_errors_property": empty_errors_property,
    },
    "bsn": {
        "alter_prefill_default_values": alter_prefill_default_values,
        "fix_empty_validate_lengths": fix_empty_validate_lengths,
        "rename_identifier_role_authorizee": rename_identifier_role_authorizee,
        "fix_empty_default_value": fix_empty_default_value,
        "remove_empty_conditional_values": remove_empty_conditional_values,
    },
    "cosign": {
        "fix_empty_validate_lengths": fix_empty_validate_lengths,
    },
    "addressNL": {
        "ensure_addressnl_has_deriveAddress": ensure_addressnl_has_deriveAddress
    },
    "editgrid": {
        "fix_empty_default_value": fix_empty_default_value,
    },
    "signature": {
        "fix_empty_default_value": fix_empty_default_value,
    },
    "content": {
        "remove_empty_conditional_values": remove_empty_conditional_values,
    },
    "fieldset": {
        "remove_empty_conditional_values": remove_empty_conditional_values,
    },
    # Layout components
    "columns": {
        "fix_column_sizes": fix_column_sizes,
    },
}
"""A mapping of the component types to their converter functions.

Keys are ``component["type"]`` values, and values are dictionaries keyed by a
unique converter identifier and the function to do the actual conversion.
"""
