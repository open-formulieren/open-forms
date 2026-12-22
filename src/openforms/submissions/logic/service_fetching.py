import json
from dataclasses import dataclass

from django.core.cache import cache
from django.core.cache.backends.base import DEFAULT_TIMEOUT

import structlog
from json_logic import UNDEFINED_VALUE, jsonLogic
from zgw_consumers.client import build_client
from zgw_consumers.nlx import NLXClient

from openforms.contrib.client import LoggingMixin
from openforms.formio.service import FormioData
from openforms.forms.models import FormVariable
from openforms.pre_requests.clients import PreRequestClientContext, PreRequestMixin
from openforms.submissions.models import Submission
from openforms.typing import JSONObject, JSONValue
from openforms.utils.jq_wrappers import run_jq
from openforms.variables.models import DataMappingTypes, ServiceFetchConfiguration

logger = structlog.stdlib.get_logger(__name__)


@dataclass
class FetchResult:
    value: JSONValue
    request_parameters: JSONObject
    response_json: JSONValue
    # zds Client returns json, we don't have access to
    # response_body: str  # base64 as services could return any bytearray
    # response_headers: JSONObject


class ServiceFetchClient(PreRequestMixin, LoggingMixin, NLXClient):
    """
    Generic client based on the :func:`zgw_consumers.build_client` default.

    It adds the logging mixin so that more metadata is bound to the structlog
    context, and supports the pre-request plugin machinery which allows plugins to
    intercept and modify the requests being made.
    """


def perform_service_fetch(
    var: FormVariable,
    context: FormioData,
    submission: Submission | None = None,
) -> FetchResult | None:
    """Fetch a value from a http-service, perform a transformation on it and
    return the result.

    Form variables may receive their value from external (HTTP-based) services.
    For this a configuration object is required specifying the details on where
    and how to retrieve the data, and how to transform that data into something
    that can be stored in a form variable and be used in form fields and logic.
    The result is presented as a form variable value for a given submission
    instance.

    The value returned by the request is cached using the submission UUID and the
    arguments to the request (hashed to make a cache key).
    """
    submission_uuid = str(submission.uuid) if submission else ""
    log = logger.bind(variable=var.key, submission_uuid=submission_uuid)
    log.info("perform_service_fetch_started")

    if not var.service_fetch_configuration:
        raise ValueError(
            f"Can't perform service fetch on {var}. "
            "It needs a service_fetch_configuration."
        )

    fetch_config: ServiceFetchConfiguration = var.service_fetch_configuration
    req_context: PreRequestClientContext = {"submission": submission}
    client = build_client(
        fetch_config.service, client_factory=ServiceFetchClient, context=req_context
    )
    request_args = fetch_config.request_arguments(context)

    def _do_fetch():
        with client:
            log.info("perform_service_fetch_http_call_started")
            response = client.request(**request_args)
            response.raise_for_status()
        data = response.json()
        log.info("perform_service_fetch_http_call_done")
        return data

    if not submission_uuid:
        raw_value = _do_fetch()
    else:
        cache_key = hash(submission_uuid + json.dumps(request_args, sort_keys=True))
        timeout = (
            _timeout
            if (_timeout := fetch_config.cache_timeout) is not None
            else DEFAULT_TIMEOUT
        )
        raw_value = cache.get_or_set(cache_key, default=_do_fetch, timeout=timeout)

    match fetch_config.data_mapping_type, fetch_config.mapping_expression:
        case DataMappingTypes.jq, expression:
            # XXX raise warning if len(result) > 1 ?
            value = run_jq(expression, raw_value)
        case DataMappingTypes.json_logic, expression:
            value = jsonLogic(expression, raw_value, use_var_undefined=True)
            # variables are returned as UNDEFINED_VALUE when use_var_undefined is set to
            # True and they are missing from the context entirely. If they are present in
            # the context and None, then the output will be None.
            if value is UNDEFINED_VALUE:
                return None
        case _:
            value = raw_value

    log.info("perform_service_fetch_done")

    return FetchResult(
        value=value,
        request_parameters=request_args,
        response_json=raw_value,
    )
