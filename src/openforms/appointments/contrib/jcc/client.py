from zeep.client import Client

from soap.client import build_client

from .exceptions import NoJCCServiceConfigured
from .models import JccConfig


def get_client() -> Client:
    config = JccConfig.get_solo()
    if config.service is None:
        raise NoJCCServiceConfigured("No JCC service defined, aborting!")
    return build_client(config.service)
