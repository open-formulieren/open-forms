import re
from collections.abc import Mapping, MutableMapping, Sequence
from copy import deepcopy
from datetime import date, datetime
from typing import Literal, Protocol, assert_never
from uuid import UUID

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
    validate_email,
)
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.html import format_html
from django.utils.translation import get_language, gettext as _

import structlog
from glom import Path, glom
from rest_framework import ISO_8601, serializers
from rest_framework.fields import get_error_detail
from rest_framework.request import Request

from formio import (
    BSN,
    IBAN,
    AddressNL,
    Children,
    Content,
    CosignV1,
    CosignV2,
    CustomerProfile,
    Date,
    DateTime,
    LicensePlate,
    Map,
    NpFamilyMembers,
    Option,
    Partners,
    Postcode,
    Selectboxes,
    SoftRequiredErrors,
)
from formio.components.customer_profile import DigitalAddressType
from formio.components.map import InitialCenter, Lat, Lon, Overlay
from formio.components.selectboxes import SelectboxesExtensions, SelectboxesValidate
from formio.typing import ComponentValue
from of_datetime_utils import TIMEZONE_AMS, datetime_in_amsterdam
from openforms.api.geojson import (
    GeoJsonGeometryPolymorphicSerializer,
    GeoJsonGeometryTypes,
)
from openforms.authentication.service import AuthAttribute
from openforms.config.constants import FamilyMembersDataAPIChoices
from openforms.config.models import GlobalConfiguration, MapTileLayer, MapWMSTileLayer
from openforms.contrib.customer_interactions.update import (
    update_customer_interaction_data,
)
from openforms.forms.models import FormVariable
from openforms.prefill.contrib.customer_interactions.variables import (
    fetch_user_variable_from_profile_component,
)
from openforms.prefill.contrib.family_members.plugin import (
    PLUGIN_IDENTIFIER as FM_PLUGIN_IDENTIFIER,
)
from openforms.submissions.models import Submission
from openforms.typing import JSONObject, JSONValue
from openforms.utils.json_schema import GEO_JSON_COORDINATE_SCHEMAS, to_multiple
from openforms.utils.validators import BSNValidator, IBANValidator
from openforms.validations.service import PluginValidator
from openforms.variables.constants import FormVariableDataTypes, FormVariableSources

from ..dynamic_config.date import mutate as mutate_min_max_validation
from ..formatters.custom import (
    AddressNLFormatter,
    BSNFormatter,
    CosignFormatter,
    CustomerProfileFormatter,
    DateFormatter,
    DateTimeFormatter,
    MapFormatter,
    PostcodeFormatter,
)
from ..formatters.formio import DefaultFormatter
from ..registry import BasePlugin, ComponentPreRegistrationResult, register
from ..service import FormioData
from ..typing.custom import DigitalAddress
from .np_family_members.haal_centraal import get_np_family_members_haal_centraal
from .np_family_members.stuf_bg import get_np_family_members_stuf_bg
from .utils import _normalize_pattern, salt_location_message
from .validators import EmailVerificationValidator

logger = structlog.stdlib.get_logger(__name__)


GEO_JSON_TYPE_TO_INTERACTION: Mapping[
    GeoJsonGeometryTypes, Literal["marker", "polygon", "polyline"]
] = {
    GeoJsonGeometryTypes.point: "marker",
    GeoJsonGeometryTypes.polygon: "polygon",
    GeoJsonGeometryTypes.line_string: "polyline",
}

POSTCODE_REGEX = r"^[1-9][0-9]{3} ?(?!sa|sd|ss|SA|SD|SS)[a-zA-Z]{2}$"
HOUSE_NUMBER_REGEX = r"^\d{1,5}$"
HOUSE_LETTER_REGEX = r"^[a-zA-Z]$"
HOUSE_NUMBER_ADDITION_REGEX = r"^[a-zA-Z0-9]{1,4}$"


@register("date")
class DatePlugin(BasePlugin[Date]):
    formatter = DateFormatter
    data_type = FormVariableDataTypes.date
    empty_value = None

    @staticmethod
    def normalizer(component: Date, value: str | None) -> str | None:
        if value == "":
            return None
        return value

    def mutate_config_dynamically(
        self, component: Date, submission: Submission, data: FormioData
    ) -> None:
        """
        Implement the behaviour for our custom date component options.

        In the JS, this component type inherits from Formio datetime component. See
        ``src/openforms/js/components/form/date.js`` for the various configurable options.
        """
        mutate_min_max_validation(component, data)

    def build_serializer_field(
        self, component: Date, parent_key_prefix: str
    ) -> serializers.DateField | serializers.ListField:
        """
        Accept date values.

        Additional validation is taken from the datePicker configuration, which is also
        set dynamically through our own backend (see :meth:`mutate_config_dynamically`).
        """
        # relevant validators: required, datePicker.minDate and datePicker.maxDate
        validate = component.validate
        required = validate is not None and validate.required
        validators = []
        if date_picker := component.date_picker:
            if min_date := date_picker.min_date:
                min_value = datetime_in_amsterdam(
                    datetime.fromisoformat(min_date)
                ).date()
                validators.append(MinValueValidator(min_value))

            if max_date := date_picker.max_date:
                max_value = datetime_in_amsterdam(
                    datetime.fromisoformat(max_date)
                ).date()
                validators.append(MaxValueValidator(max_value))

        base = serializers.DateField(
            required=required,
            allow_null=not required,
            validators=validators,
        )
        return serializers.ListField(child=base) if component.multiple else base

    @staticmethod
    def as_json_schema(component: Date) -> JSONObject:
        required = component.validate.required

        # empty value for a date component/variable is None/null as of Open Forms 4.1
        date_schema_type = ["string"]
        if not required:
            date_schema_type += ["null"]

        date_schema = {"type": date_schema_type, "format": "date"}
        if not required:
            date_schema = {
                "oneOf": [
                    date_schema,
                    # DeprecationWarning remove in Open Forms 5.0 - empty strings for
                    # empty date values are replaced with null, always
                    {"const": ""},
                ],
            }

        base = {"title": component.label, **date_schema}
        return to_multiple(base) if component.multiple else base


class DateTimeField(serializers.DateTimeField):
    def to_internal_value(self, data):
        # we *only* accept datetimes in ISO-8601 format. Python will happily parse a
        # YYYY-MM-DD string as a datetime (with hours/minutes set to 0). For a component
        # specifically aimed at datetimes, this is not a valid input.
        if data and isinstance(data, str) and "T" not in data:
            self.fail("invalid", format="YYYY-MM-DDTHH:mm:ss+XX:YY")
        return super().to_internal_value(data)


def _normalize_validation_datetime(value: str) -> datetime:
    """
    Takes a string expected to contain an ISO-8601 datetime and normalizes it.

    Seconds and time zone information may be missing. If it is, assume Europe/Amsterdam.

    :return: Time-zone aware datetime.
    """
    parsed = datetime.fromisoformat(value)
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone=TIMEZONE_AMS)
    return parsed


@register("datetime")
class DatetimePlugin(BasePlugin[DateTime]):
    formatter = DateTimeFormatter
    data_type = FormVariableDataTypes.datetime
    empty_value = None

    @staticmethod
    def normalizer(component: DateTime, value: str | None) -> str | None:
        if value == "":
            return None
        return value

    def mutate_config_dynamically(
        self,
        component: DateTime,
        submission: Submission,
        data: FormioData,
    ) -> None:
        """
        Implement the behaviour for our custom datetime component options.
        """
        mutate_min_max_validation(component, data)

    def build_serializer_field(
        self, component: DateTime, parent_key_prefix: str
    ) -> DateTimeField | serializers.ListField:
        """
        Accept datetime values.

        Additional validation is taken from the datePicker configuration, which is also
        set dynamically through our own backend (see :meth:`mutate_config_dynamically`).
        """
        # relevant validators: required, datePicker.minDate and datePicker.maxDate
        validate = component.validate
        required = validate is not None and validate.required
        validators = []

        if date_picker := component.date_picker:
            if min_date := date_picker.min_date:
                min_value = _normalize_validation_datetime(min_date)
                validators.append(MinValueValidator(min_value))

            if max_date := date_picker.max_date:
                max_value = _normalize_validation_datetime(max_date)
                validators.append(MaxValueValidator(max_value))

        base = DateTimeField(
            input_formats=[ISO_8601],
            required=required,
            allow_null=not required,
            validators=validators,
        )
        return serializers.ListField(child=base) if component.multiple else base

    @staticmethod
    def as_json_schema(component: DateTime) -> JSONObject:
        required = component.validate.required

        # empty value for a date component/variable is None/null as of Open Forms 4.1
        datetime_schema_type = ["string"]
        if not required:
            datetime_schema_type += ["null"]

        datetime_schema = {"type": datetime_schema_type, "format": "date-time"}
        if not required:
            datetime_schema = {
                "oneOf": [
                    datetime_schema,
                    # DeprecationWarning remove in Open Forms 5.0 - empty strings for
                    # empty date values are replaced with null, always
                    {"const": ""},
                ],
            }

        base = {"title": component.label, **datetime_schema}
        return to_multiple(base) if component.multiple else base


@register("map")
class MapPlugin(BasePlugin[Map]):
    formatter = MapFormatter
    data_type = FormVariableDataTypes.object
    empty_value = None

    def mutate_config_dynamically(
        self, component: Map, submission: Submission, data: FormioData
    ) -> None:
        if (identifier := component.tile_layer_identifier) is not None:
            tile_layer = MapTileLayer.objects.filter(identifier=identifier).first()
            if tile_layer is not None:
                # Add the tile layer url information
                component.tile_layer_url = tile_layer.url

        if overlays := component.overlays:
            # inject the map layer URLs for the SDK
            wms_uuids = (overlay.uuid for overlay in overlays if overlay.type == "wms")
            wms_layers: Mapping[UUID, str] = {
                uuid: str(url)
                for (uuid, url) in MapWMSTileLayer.objects.filter(
                    uuid__in=wms_uuids
                ).values_list("uuid", "url")
            }
            updated_overlays: list[Overlay] = []
            for overlay in overlays:
                # only keep overlays that don't have stale UUID references
                if not (wms_layer_url := wms_layers.get(overlay.uuid)):
                    continue
                overlay.url = wms_layer_url
                updated_overlays.append(overlay)
            component.overlays = updated_overlays

    @staticmethod
    def rewrite_for_request(component: Map, request: Request):
        if not component.use_config_default_map_settings:
            return

        config = GlobalConfiguration.get_solo()
        component.default_zoom = config.form_map_default_zoom_level
        if not component.initial_center:
            component.initial_center = InitialCenter()
        component.initial_center.lat = Lat(config.form_map_default_latitude)
        component.initial_center.lng = Lon(config.form_map_default_longitude)

    def build_serializer_field(
        self, component: Map, parent_key_prefix: str
    ) -> GeoJsonGeometryPolymorphicSerializer:
        validate = component.validate
        required = validate is not None and validate.required
        return GeoJsonGeometryPolymorphicSerializer(
            required=required, allow_null=not required
        )

    @staticmethod
    def as_json_schema(component: Map) -> JSONObject:
        interactions = component.interactions

        properties: list[JSONObject] = [
            {
                "properties": {
                    "type": {"type": "string", "const": geometry_type},
                    "coordinates": GEO_JSON_COORDINATE_SCHEMAS[geometry_type],
                },
                "additionalProperties": False,
            }
            for geometry_type in GeoJsonGeometryTypes
            # Only include the schema of types that are allowed
            if getattr(interactions, GEO_JSON_TYPE_TO_INTERACTION[geometry_type])
        ]

        schema: JSONObject = {
            "title": component.label,
            "type": "object",
            "required": ["type", "coordinates"],
        }
        if len(properties) == 1:
            schema.update(properties[0])
        else:
            schema["oneOf"] = properties

        return schema


@register("postcode")
class PostcodePlugin(BasePlugin[Postcode]):
    formatter = PostcodeFormatter
    data_type = FormVariableDataTypes.string
    empty_value = ""

    @staticmethod
    def normalizer(component: Postcode, value: str) -> str:
        """
        A postcode must be 4 digits followed by a space and two uppercase letters.
        """
        if not value:
            return value

        value = value.upper()
        # insert a space if the fifth char is not a space, leave all the rest of
        # the input untouched to not tamper with user input.
        if len(value) >= 5 and value[4] != " ":
            value = f"{value[:4]} {value[4:]}"

        return value

    def build_serializer_field(
        self, component: Postcode, parent_key_prefix: str
    ) -> serializers.CharField | serializers.ListField:
        validate = component.validate
        required = validate is not None and validate.required
        # dynamically add in more kwargs based on the component configuration
        extra = {}
        validators = []
        if validate:
            # adding in the validator is more explicit than changing to
            # serializers.RegexField, which essentially does the same.
            if pattern := validate.pattern:
                validators.append(
                    RegexValidator(
                        _normalize_pattern(pattern),
                        message=_("This value does not match the required pattern."),
                    )
                )

            if plugin_ids := validate.plugins:
                validators.append(PluginValidator(plugin_ids))

        if validators:
            extra["validators"] = validators

        base = serializers.CharField(
            required=required, allow_blank=not required, **extra
        )
        return serializers.ListField(child=base) if component.multiple else base

    @staticmethod
    def as_json_schema(component: Postcode) -> JSONObject:
        pattern = POSTCODE_REGEX
        if validate := component.validate:
            if validate.pattern:
                pattern = validate.pattern

        base: JSONObject = {
            "title": component.label,
            "type": "string",
            "pattern": pattern,
        }
        return to_multiple(base) if component.multiple else base


class FamilyMembersHandler(Protocol):
    def __call__(
        self,
        bsn: str,
        include_children: bool,
        include_partners: bool,
        submission: Submission | None = ...,
    ) -> list[tuple[str, str]]: ...


@register("npFamilyMembers")
class NPFamilyMembersPlugin(BasePlugin[NpFamilyMembers]):
    # not actually relevant, as we transform the component into a different type
    formatter = DefaultFormatter
    data_type = FormVariableDataTypes.object
    empty_value = {}

    def build_serializer_field(
        self, component: NpFamilyMembers, parent_key_prefix: str
    ) -> serializers.Field:
        raise NotImplementedError()

    @staticmethod
    def _get_handler() -> FamilyMembersHandler:
        handlers = {
            FamilyMembersDataAPIChoices.haal_centraal: get_np_family_members_haal_centraal,
            FamilyMembersDataAPIChoices.stuf_bg: get_np_family_members_stuf_bg,
        }
        config = GlobalConfiguration.get_solo()
        return handlers[config.family_members_data_api]

    def mutate_config_dynamically(
        self, component: NpFamilyMembers, submission: Submission, data: FormioData
    ) -> Content | Selectboxes:
        key = component.key
        # Check authentication details/status before proceeding
        has_bsn = (
            submission.is_authenticated
            and submission.auth_info.attribute == AuthAttribute.bsn
        )
        if not has_bsn:
            return Content(
                key=key,
                html=format_html(
                    "<p>{message}</p>",
                    message=_("Selecting family members is currently not available."),
                ),
            )

        bsn = submission.auth_info.value

        # get the available values
        handler = self._get_handler()
        # make the API call
        # TODO: this should eventually be replaced with logic rules/variables that
        # retrieve data from an "arbitrary source", which will cause the data to
        # become available in the ``data`` argument instead.
        child_choices = handler(
            bsn,
            include_children=component.include_children,
            include_partners=component.include_partners,
            submission=submission,
        )

        return Selectboxes(
            key=key,
            label=component.label,
            clear_on_hide=component.clear_on_hide,
            conditional=component.conditional,
            description=component.description,
            # TODO: translated errors - check if that's assigned before or after this
            # hook
            hidden=component.hidden,
            is_sensitive_data=component.is_sensitive_data,
            open_forms=SelectboxesExtensions(
                data_src="manual",
                translations=component.open_forms.translations
                if component.open_forms
                else {},
            ),
            registration=component.registration,
            show_in_email=component.show_in_email,
            show_in_pdf=component.show_in_pdf,
            show_in_summary=component.show_in_summary,
            tooltip=component.tooltip,
            translated_errors={
                lang: {property: message}
                for lang, message_translations in translations.items()
                for property, message in message_translations.items()
                if property == "required"
            }
            if (translations := component.translated_errors)
            else None,
            validate=SelectboxesValidate(
                required=component.validate.required,
            )
            if component.validate
            else None,
            values=[Option(value=value, label=label) for value, label in child_choices],
        )

    @staticmethod
    def as_json_schema(component: NpFamilyMembers) -> JSONObject:
        # This component plugin is transformed into a SelectBoxes component, so a schema
        # is not relevant here
        raise NotImplementedError()


@register("bsn")
class BSNPlugin(BasePlugin[BSN]):
    formatter = BSNFormatter
    data_type = FormVariableDataTypes.string
    empty_value = ""

    def build_serializer_field(
        self, component: BSN, parent_key_prefix: str
    ) -> serializers.CharField | serializers.ListField:
        validate = component.validate
        required = validate is not None and validate.required

        # dynamically add in more kwargs based on the component configuration
        extra = {}
        validators = [BSNValidator()]
        if validate and (plugin_ids := validate.plugins):
            validators.append(PluginValidator(plugin_ids))

        extra["validators"] = validators

        base = serializers.CharField(
            required=required,
            allow_blank=not required,
            # FIXME: should always be False, but formio client sends `null` for
            # untouched fields :( See #4068
            allow_null=component.multiple,
            **extra,
        )
        return serializers.ListField(child=base) if component.multiple else base

    @staticmethod
    def as_json_schema(component: BSN) -> JSONObject:
        base: JSONObject = {
            "title": component.label,
            "type": "string",
            "pattern": r"^\d{9}$",
            "format": "nl-bsn",
        }
        return to_multiple(base) if component.multiple else base


class AddressValueSerializer(serializers.Serializer):
    postcode = serializers.RegexField(POSTCODE_REGEX)
    houseNumber = serializers.RegexField(HOUSE_NUMBER_REGEX)
    houseLetter = serializers.RegexField(
        HOUSE_LETTER_REGEX, required=False, allow_blank=True
    )
    houseNumberAddition = serializers.RegexField(
        HOUSE_NUMBER_ADDITION_REGEX,
        required=False,
        allow_blank=True,
    )
    streetName = serializers.CharField(
        label=_("street name"),
        help_text=_("Derived street name"),
        required=False,
        allow_blank=True,
    )
    city = serializers.CharField(
        label=_("city"),
        help_text=_("Derived city"),
        required=False,
        allow_blank=True,
    )
    secretStreetCity = serializers.CharField(
        label=_("city and street name secret"),
        help_text=_("Secret for the combination of city and street name"),
        required=False,
        allow_blank=True,
    )

    def __init__(self, *, component: AddressNL | None = None, **kwargs):
        self.derive_address = kwargs.pop("derive_address", None)
        self.component = component
        super().__init__(**kwargs)

    def get_fields(self):
        fields = super().get_fields()

        # if the field as a whole is not required, postcode & house number become
        # optional
        postcode = fields["postcode"]
        assert isinstance(postcode, serializers.RegexField)
        postcode.allow_blank = not self.required

        house_number = fields["houseNumber"]
        assert isinstance(house_number, serializers.RegexField)
        house_number.allow_blank = not self.required
        return fields

    def validate_city(self, value: str) -> str:
        if (
            self.component
            and (open_forms := self.component.open_forms)
            and (components := open_forms.components)
            and (city := components.city)
            and (validate := city.validate)
            and (city_regex := validate.pattern)
        ):
            if not re.fullmatch(city_regex, value):
                language_code = get_language().split("-")[0]
                error_message = glom(
                    self.component,
                    Path(
                        "open_forms",
                        "components",
                        "city",
                        "translated_errors",
                        language_code,
                        "pattern",
                    ),
                    default=_("City does not match the specified pattern."),
                )
                raise serializers.ValidationError(error_message, code="invalid")
        return value

    def validate_postcode(self, value: str) -> str:
        if (
            self.component
            and (open_forms := self.component.open_forms)
            and (components := open_forms.components)
            and (postcode := components.postcode)
            and (validate := postcode.validate)
            and (postcode_regex := validate.pattern)
        ):
            if not re.fullmatch(postcode_regex, value):
                language_code = get_language().split("-")[0]
                error_message = glom(
                    self.component,
                    Path(
                        "open_forms",
                        "components",
                        "postcode",
                        "translated_errors",
                        language_code,
                        "pattern",
                    ),
                    default=_("Postcode does not match the specified pattern."),
                )
                raise serializers.ValidationError(error_message, code="invalid")
        return value.upper().replace(" ", "")

    def validate(self, attrs):
        attrs = super().validate(attrs)

        city = attrs.get("city", "")
        street_name = attrs.get("streetName", "")
        postcode = attrs.get("postcode", "")
        number = attrs.get("houseNumber", "")

        if bool(postcode) != bool(number):
            raise serializers.ValidationError(
                _("Both postal code and house number need to be filled in"),
                code="invalid",
            )

        if self.derive_address and postcode and number:
            existing_hmac = attrs.get("secretStreetCity", "")

            computed_hmac = salt_location_message(
                {
                    "postcode": postcode,
                    "number": number,
                    "city": city,
                    "street_name": street_name,
                }
            )

            if not constant_time_compare(existing_hmac, computed_hmac):
                raise serializers.ValidationError(
                    _("Invalid secret city - street name combination"),
                    code="invalid",
                )

        return attrs


@register("addressNL")
class AddressNLPlugin(BasePlugin[AddressNL]):
    formatter = AddressNLFormatter
    data_type = FormVariableDataTypes.object
    # addressNL is a composite field, and rendering it in the UI will cause the
    # sub-paths to be set. We can't use `null` as empty value, as that would
    # lead to inconsistent empty-checks, as you want to reliably point to
    # {"var": "myComponent.postcode"} for a test against empty string
    empty_value = {
        "postcode": "",
        "houseNumber": "",
        "houseLetter": "",
        "houseNumberAddition": "",
        "streetName": "",
        "city": "",
        "secretStreetCity": "",
        "autoPopulated": False,
    }

    def build_serializer_field(
        self, component: AddressNL, parent_key_prefix: str
    ) -> AddressValueSerializer:
        validate = component.validate
        required = validate is not None and validate.required

        extra = {}
        validators = []
        if validate and (plugin_ids := validate.plugins):
            validators.append(PluginValidator(plugin_ids))

        extra["validators"] = validators

        return AddressValueSerializer(
            derive_address=component.derive_address,
            required=required,
            allow_null=not required,
            component=component,
            **extra,
        )

    @staticmethod
    def as_json_data(component: AddressNL, value: ComponentValue) -> ComponentValue:
        """
        Drop internal keys from the data.
        """
        assert isinstance(value, dict)
        value = value.copy()
        # remove internal data
        value.pop("secretStreetCity", None)
        return value

    @staticmethod
    def as_json_schema(component: AddressNL) -> JSONObject:
        postcode_regex = POSTCODE_REGEX
        city_regex: str = ""

        if (open_forms := component.open_forms) and (
            components := open_forms.components
        ):
            if (postcode := components.postcode) and (p_validate := postcode.validate):
                if p_pattern := p_validate.pattern:
                    postcode_regex = p_pattern
            if (city := components.city) and (c_validate := city.validate):
                if c_pattern := c_validate.pattern:
                    city_regex = c_pattern

        base: JSONObject = {
            "title": component.label,
            "type": "object",
            "properties": {
                "city": {"type": "string"},
                "houseLetter": {"type": "string", "pattern": HOUSE_LETTER_REGEX},
                "houseNumber": {"type": "string", "pattern": HOUSE_NUMBER_REGEX},
                "houseNumberAddition": {
                    "type": "string",
                    "pattern": HOUSE_NUMBER_ADDITION_REGEX,
                },
                "postcode": {"type": "string", "pattern": postcode_regex},
                "streetName": {"type": "string"},
                "autoPopulated": {"type": "boolean"},
            },
            "required": ["houseNumber", "postcode"],
        }

        if city_regex:
            assert isinstance(base["properties"], dict)
            assert isinstance(base["properties"]["city"], dict)
            base["properties"]["city"]["pattern"] = city_regex

        return base


class PartnerSerializer(serializers.Serializer):
    bsn = serializers.CharField(
        label=_("bsn"),
        max_length=9,
        help_text=_("The BSN of the partner"),
        validators=[BSNValidator()],
    )
    initials = serializers.CharField(
        label=_("initials"),
        help_text=_("The initials of the partner"),
        allow_blank=True,
    )
    affixes = serializers.CharField(
        label=_("affixes"),
        help_text=_("The affixes of the partner"),
        allow_blank=True,
    )
    lastName = serializers.CharField(
        label=_("last name"),
        help_text=_("The last name of the partner"),
        allow_blank=True,
    )
    dateOfBirth = serializers.DateField(
        label=_("date of birth"),
        help_text=_("The date of birth of the partner"),
    )

    def __init__(self, **kwargs):
        self.component: Partners | None = kwargs.pop("component", None)
        super().__init__(**kwargs)


class PartnerListField(serializers.Field):
    def __init__(self, component: Partners, **kwargs):
        self.component = component
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if not isinstance(data, list):
            raise serializers.ValidationError("Expected a list of partners.")

        serializer = PartnerSerializer(
            data=data,
            many=True,
            component=self.component,
        )
        serializer.is_valid(raise_exception=True)

        validated = serializer.validated_data
        self.validate_list(validated)
        return validated

    def to_representation(self, value):
        return PartnerSerializer(value, many=True, component=self.component).data

    def validate_list(self, partners):
        component_key = self.component.key
        submission = self.context["submission"]
        state = submission.variables_state
        prefill_data = state.get_prefilled_data()

        fm_immutable_variable = FormVariable.objects.filter(
            source=FormVariableSources.user_defined,
            prefill_plugin=FM_PLUGIN_IDENTIFIER,
            prefill_options__mutable_data_form_variable=component_key,
            form=submission.form,
        ).first()
        if fm_immutable_variable:
            # we do not receive these fields from the frontend (since they are not used
            # for now) so we have to exclude them from the data that needs validation
            initial_value = [
                {
                    key: (
                        # date format for StUF-BG (yyyymmdd) is different from HaalCentraal
                        # (yyyy-MM-dd)
                        date.fromisoformat(value)
                        if key == "dateOfBirth" and value
                        else value
                    )
                    for key, value in partner.items()
                    if key not in ("dateOfBirthPrecision", "firstNames", "deceased")
                }
                for partner in prefill_data[fm_immutable_variable.key]
            ]

            if initial_value and initial_value != partners:
                raise serializers.ValidationError(
                    _("The family members prefill data may not be altered.")
                )


@register("partners")
class PartnersPlugin(BasePlugin[Partners]):
    formatter = DefaultFormatter
    data_type = FormVariableDataTypes.array
    data_subtype = FormVariableDataTypes.partners
    empty_value = []

    def build_serializer_field(
        self, component: Partners, parent_key_prefix: str
    ) -> PartnerListField:
        return PartnerListField(component=component)

    @staticmethod
    def as_json_data(component: Partners, value: ComponentValue) -> ComponentValue:
        """
        Drop the internal data keys from the partner objects.
        """
        assert isinstance(value, Sequence)
        value = deepcopy(value)
        for partner in value:
            assert isinstance(partner, MutableMapping)
            partner.pop("dateOfBirthPrecision", None)
            partner.pop("__addedManually", None)
        return value

    @staticmethod
    def as_json_schema(component: Partners) -> JSONObject:
        schema: JSONObject = {
            "title": component.label,
            "type": "array",
            "items": {
                "type": "object",
                "required": ["bsn"],
                "properties": {
                    "bsn": {
                        "type": "string",
                        "pattern": r"^\d{9}$",
                        "format": "nl-bsn",
                    },
                    "initials": {"type": "string"},
                    "affixes": {"type": "string"},
                    "lastName": {"type": "string"},
                    "dateOfBirth": {"type": "string", "format": "date"},
                    # obtained from prefill, not exposed in the UI.
                    "firstNames": {"type": "string"},
                },
                "additionalProperties": False,
            },
        }
        return schema


class ChildSerializer(serializers.Serializer):
    bsn = serializers.CharField(
        label=_("bsn"),
        max_length=9,
        help_text=_("The BSN of the child"),
        validators=[BSNValidator()],
    )
    firstNames = serializers.CharField(
        label=_("firstNames"),
        help_text=_("The first names of the child"),
        allow_blank=True,
    )
    dateOfBirth = serializers.DateField(
        label=_("date of birth"),
        help_text=_("The date of birth of the child"),
    )
    selected = serializers.BooleanField(
        label=_("selected"),
        allow_null=True,
        help_text=_(
            "Whether the child is selected by the user or not for further processing"
        ),
    )

    def __init__(self, **kwargs):
        self.component: Children | None = kwargs.pop("component", None)
        super().__init__(**kwargs)


class ChildListField(serializers.Field):
    def __init__(self, component: Children, **kwargs):
        self.component = component
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if not isinstance(data, list):
            raise serializers.ValidationError("Expected a list of children.")

        serializer = ChildSerializer(
            data=data,
            many=True,
            component=self.component,
        )
        serializer.is_valid(raise_exception=True)

        validated = serializer.validated_data
        self.validate_list(validated)
        return validated

    def to_representation(self, value):
        return ChildSerializer(value, many=True, component=self.component).data

    # TODO
    # Add proper type hints when #2324 is completed (sync the frontend with the backend)
    def validate_list(self, children):
        component_key = self.component.key
        submission = self.context["submission"]
        state = submission.variables_state
        prefill_data = state.get_prefilled_data()

        fm_immutable_variable = FormVariable.objects.filter(
            source=FormVariableSources.user_defined,
            prefill_plugin=FM_PLUGIN_IDENTIFIER,
            prefill_options__mutable_data_form_variable=component_key,
            form=submission.form,
        ).first()

        if fm_immutable_variable:
            # we do not receive these fields from the frontend (since they are not used
            # for now) so we have to exclude them from the data that needs validation.
            initial_value = [
                {
                    key: (
                        # date format for StUF-BG (yyyymmdd) is different from HaalCentraal
                        # (yyyy-MM-dd)
                        date.fromisoformat(value)
                        if key == "dateOfBirth" and value
                        else value
                    )
                    for key, value in child.items()
                    if key
                    not in (
                        "dateOfBirthPrecision",
                        "lastName",
                        "affixes",
                        "initials",
                        "deceased",
                    )
                }
                for child in prefill_data[fm_immutable_variable.key]
            ]

            if not self.selection_state_untampered(children):
                raise serializers.ValidationError(_("Invalid data."))

            # We also receive the boolean `selected` which is set on the frontend and
            # therefore should not be part of the data for validation (in combination
            # with the retrieved data from the external source)
            mutated_children = deepcopy(children)
            for child in mutated_children:
                child.pop("selected", None)

            if initial_value and initial_value != mutated_children:
                raise serializers.ValidationError(
                    _("The family members prefill data may not be altered.")
                )

    # TODO
    # Add proper type hints when #2324 is completed (sync the frontend with the backend)
    def selection_state_untampered(self, children) -> bool:
        """
        Validate the values of the `selected` key defined on the frontend.

        When the component allows selecting children, the value of the `selected` key
        should be of type boolean, otherwise it should be None.
        """
        selection_allowed = self.component.enable_selection
        if selection_allowed:
            return all(isinstance(child["selected"], bool) for child in children)
        else:
            return all(child["selected"] is None for child in children)


@register("children")
class ChildrenPlugin(BasePlugin[Children]):
    formatter = DefaultFormatter
    data_type = FormVariableDataTypes.array
    data_subtype = FormVariableDataTypes.children
    empty_value = []

    def build_serializer_field(
        self, component: Children, parent_key_prefix: str
    ) -> ChildListField:
        return ChildListField(component=component)

    @staticmethod
    def as_json_data(component: Children, value: ComponentValue) -> ComponentValue:
        """
        Filter out deselected children and drop internal keys from the data.
        """
        assert isinstance(value, Sequence)
        value = deepcopy(value)
        selected_children = []
        for child in value:
            assert isinstance(child, MutableMapping)
            if child.get("selected") not in (None, True):
                continue

            child.pop("dateOfBirthPrecision", None)
            child.pop("__id", None)
            child.pop("selected", None)
            child.pop("__addedManually", None)
            selected_children.append(child)

        return selected_children

    @staticmethod
    def as_json_schema(component: Children) -> JSONObject:
        schema: JSONObject = {
            "title": component.label,
            "type": "array",
            "items": {
                "type": "object",
                "required": ["bsn"],
                "properties": {
                    "bsn": {
                        "type": "string",
                        "pattern": r"^\d{9}$",
                        "format": "nl-bsn",
                    },
                    "firstNames": {"type": "string"},
                    "dateOfBirth": {"type": "string", "format": "date"},
                    # obtained from prefill, not exposed in the UI.
                    "affixes": {"type": "string"},
                    "initials": {"type": "string"},
                    "lastName": {"type": "string"},
                },
                "additionalProperties": False,
            },
        }
        return schema


@register("cosign")
class CosignV2Plugin(BasePlugin[CosignV2]):
    formatter = CosignFormatter
    data_type = FormVariableDataTypes.string
    empty_value = ""

    def build_serializer_field(
        self, component: CosignV2, parent_key_prefix: str
    ) -> serializers.EmailField:
        validate = component.validate
        required = validate is not None and validate.required
        return serializers.EmailField(required=required, allow_blank=not required)

    @staticmethod
    def as_json_schema(component: CosignV2) -> JSONObject:
        base: JSONObject = {
            "title": component.label,
            "type": "string",
            "format": "email",
        }
        return base


@register("iban")
class IbanPlugin(BasePlugin[IBAN]):
    formatter = DefaultFormatter
    data_type = FormVariableDataTypes.string
    empty_value = ""

    def build_serializer_field(
        self, component: IBAN, parent_key_prefix: str
    ) -> serializers.CharField | serializers.ListField:
        validate = component.validate
        required = validate is not None and validate.required

        base = serializers.CharField(
            required=required,
            allow_blank=not required,
            # FIXME: should always be False, but formio client sends `null` for
            # untouched fields :( See #4068
            allow_null=component.multiple,
            validators=[IBANValidator()],
        )
        return serializers.ListField(child=base) if component.multiple else base

    @staticmethod
    def as_json_schema(component: IBAN) -> JSONObject:
        # Reference: https://en.wikipedia.org/wiki/International_Bank_Account_Number#Structure
        base: JSONObject = {
            "title": component.label,
            "type": "string",
            "pattern": r"^[A-Z]{2}[0-9]{2}[A-Z0-9]{30}$",
        }
        return to_multiple(base) if component.multiple else base


@register("licenseplate")
class LicensePlatePlugin(BasePlugin[LicensePlate]):
    formatter = DefaultFormatter
    data_type = FormVariableDataTypes.string
    empty_value = ""

    def build_serializer_field(
        self, component: LicensePlate, parent_key_prefix: str
    ) -> serializers.CharField | serializers.ListField:
        validate = component.validate
        required = validate is not None and validate.required

        extra = {}
        validators = []
        # adding in the validator is more explicit than changing to
        # serializers.RegexField, which essentially does the same.
        if validate and (pattern := validate.pattern):
            validators.append(
                RegexValidator(
                    _normalize_pattern(pattern),
                    message=_("This value does not match the required pattern."),
                )
            )

        if validators:
            extra["validators"] = validators

        base = serializers.CharField(
            required=required,
            allow_blank=not required,
            # FIXME: should always be False, but formio client sends `null` for
            # untouched fields :( See #4068
            allow_null=component.multiple,
            **extra,
        )

        return serializers.ListField(child=base) if component.multiple else base

    @staticmethod
    def as_json_schema(component: LicensePlate) -> JSONObject:
        # NOTE: the pattern does not take into account letters that are not allowed
        # by the government.
        base: JSONObject = {
            "title": component.label,
            "type": "string",
            "pattern": r"^[a-zA-Z0-9]{1,3}-[a-zA-Z0-9]{1,3}-[a-zA-Z0-9]{1,3}$",
        }
        return to_multiple(base) if component.multiple else base


class ProfileValueSerializer(serializers.ListSerializer):
    def validate(self, attrs):
        values: list[DigitalAddress] = super().validate(attrs)

        existing_types: list[DigitalAddressType] = []
        for address_data in attrs:
            type = address_data["type"]
            if type in existing_types:
                raise serializers.ValidationError(
                    _(
                        "You cannot submit multiple digital addresses for the type '{type}'."
                    ).format(type=type)
                )

            existing_types.append(type)

        # if the field is required and no addresses are filled out, that's a paddling
        if self.required and not any(address["address"] for address in values):
            raise serializers.ValidationError(
                _("This field is required."), code="required"
            )

        return values


class DigitalAddressSerializer(serializers.Serializer):
    address = serializers.CharField(
        label=_("address"),
        help_text=_("The digital address value."),
        allow_blank=True,
    )
    type = serializers.ChoiceField(
        label=_("type"),
        choices=[],  # overwritten in get_fields
        help_text=_("The type of digital address."),
    )
    preferenceUpdate = serializers.ChoiceField(
        label=_("preference update"),
        required=False,
        choices=["useOnlyOnce", "isNewPreferred"],
        help_text=_("Indicates if it is a one-off address or not."),
    )

    component_key: str | None

    class Meta:
        list_serializer_class = ProfileValueSerializer

    def __init__(self, **kwargs):
        self.digital_address_types: Sequence[DigitalAddressType] = kwargs.pop(
            "digital_address_types", []
        )
        self.component_key = kwargs.pop("component_key", None)
        super().__init__(**kwargs)

    def get_fields(self):
        fields = super().get_fields()
        assert isinstance(fields["type"], serializers.ChoiceField)
        # narrow down choices to the configured in the admin
        fields["type"].choices = self.digital_address_types
        return fields

    def _validate_email_verification(self, address: str, component_key: str) -> None:
        """
        Validate email verification.

        We perform a validation concerning the submitted email address and its verification.
        If the email address is already verified we skip extra validation on our end.
        """
        is_verified = False
        submission = self.context["submission"]
        state = submission.variables_state
        prefill_form_variable = fetch_user_variable_from_profile_component(
            submission, component_key
        )

        if prefill_form_variable:
            state = submission.variables_state
            addresses = state.get_data().get(prefill_form_variable.key, [])

            is_verified = any(
                email["address"] == address and email["verification_date"]
                for item in addresses
                if item["type"] == "email"
                for email in item["options"]
            )

        if not is_verified:
            verification_validator = EmailVerificationValidator(component_key)
            verification_validator(address, self.fields["address"])

    def validate(self, attrs):
        attrs = super().validate(attrs)

        type: DigitalAddressType = attrs["type"]
        address = attrs["address"]

        if not address:
            return attrs

        # validate address value depending on its type
        try:
            match type:
                case "email":
                    validate_email(address)

                    if self.component_key:
                        self._validate_email_verification(address, self.component_key)
                case "phoneNumber":
                    # replicate client-side validation in formio-renderer (buildPhoneNumberValidationSchema)
                    RegexValidator(
                        regex="^[+0-9][- 0-9]+$",
                        message=_("Enter a valid phone number."),
                    )(address)

                case _:  # pragma: no cover
                    assert_never(type)
        except DjangoValidationError as exc:
            detail = get_error_detail(exc)
            raise serializers.ValidationError({"address": detail})
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({"address": exc.detail})

        return attrs


@register("customerProfile")
class CustomerProfilePlugin(BasePlugin[CustomerProfile]):
    formatter = CustomerProfileFormatter
    data_type = FormVariableDataTypes.array
    data_subtype = FormVariableDataTypes.object

    def build_serializer_field(
        self, component: CustomerProfile, parent_key_prefix: str
    ) -> DigitalAddressSerializer:
        required = (
            validate.required if (validate := component.validate) is not None else False
        )
        return DigitalAddressSerializer(
            component_key=component.key,
            many=True,
            digital_address_types=component.digital_address_types,
            required=required,
            allow_null=not required,
        )

    @staticmethod
    def pre_registration_hook(
        component: CustomerProfile, submission: Submission
    ) -> ComponentPreRegistrationResult:
        """
        Write back customer profile preferences to the customer interactions API.
        """
        result: ComponentPreRegistrationResult = {}
        if not component.should_update_customer_data:
            return result

        data = update_customer_interaction_data(
            profile_key=component.key,
            submission=submission,
        )
        result["data"] = data
        return result

    @staticmethod
    def as_json_schema(component: CustomerProfile) -> JSONObject:
        schema = {
            "title": component.label,
            "type": "array",
            "items": {
                "type": "object",
                "required": ["address", "type"],
                "properties": {
                    "address": {"type": "string"},
                    "type": {
                        "type": "string",
                        "enum": component.digital_address_types,
                    },
                    "preferenceUpdate": {
                        "type": "string",
                        "enum": ["useOnlyOnce", "isNewPreferred"],
                    },
                },
                "additionalProperties": False,
            },
        }

        return schema

    def get_empty_value(self, component: CustomerProfile):
        empty_value: JSONValue = [
            {"type": channel, "address": "", "preferenceUpdate": "useOnlyOnce"}
            for channel in component.digital_address_types
        ]
        return empty_value


@register("softRequiredErrors")
class SoftRequiredErrorsPlugin(BasePlugin[SoftRequiredErrors]):
    holds_submission_data = False

    def build_serializer_field(
        self, component: SoftRequiredErrors, parent_key_prefix: str
    ) -> serializers.Field:
        raise NotImplementedError()

    @staticmethod
    def as_json_schema(component: SoftRequiredErrors) -> None:
        return None


@register("coSign")
class CoSignPlugin(BasePlugin[CosignV1]):
    holds_submission_data = False

    def build_serializer_field(
        self, component: CosignV1, parent_key_prefix: str
    ) -> serializers.Field:
        raise NotImplementedError()

    @staticmethod
    def as_json_schema(component: CosignV1) -> None:
        return None
