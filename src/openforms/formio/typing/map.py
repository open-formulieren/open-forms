from typing import Literal, NotRequired, TypedDict


class MapInitialCenter(TypedDict):
    lat: NotRequired[float]
    lng: NotRequired[float]


class MapInteractions(TypedDict):
    marker: bool
    polygon: bool
    polyline: bool


class Overlay(TypedDict):
    uuid: str | None
    label: str
    url: NotRequired[str]  # added in dynamically
    type: Literal["wms", "wfs"]
    layers: list[str]
