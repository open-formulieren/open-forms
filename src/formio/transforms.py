from collections.abc import Sequence
from typing import overload

import msgspec
from typing_extensions import TypeForm

from .components import AnyComponent
from .components.content import ContentHTML
from .typing import ComponentDict


def dec_hook(type: type[object], val: object) -> object:
    if type is ContentHTML and isinstance(val, str):
        return ContentHTML(val)
    return val


def enc_hook(val: object) -> object:
    match val:
        case ContentHTML():
            return str(val)
        case _:  # pragma: no cover
            raise TypeError(f"Type {type(val)} is not supported")


def convert_component(component_dict: ComponentDict) -> AnyComponent:
    """
    Convert a single component definition to a msgspec struct.
    """
    return msgspec.convert(component_dict, type=AnyComponent, dec_hook=dec_hook)


def convert_components[T: Sequence[AnyComponent]](
    component_dicts: Sequence[ComponentDict], into: TypeForm[T] = Sequence[AnyComponent]
) -> T:
    """
    Convert multiple component definitions to msgspec structs.
    """
    return msgspec.convert(component_dicts, type=into, dec_hook=dec_hook)


@overload
def to_python(obj: AnyComponent) -> ComponentDict: ...


@overload
def to_python(obj: Sequence[AnyComponent]) -> Sequence[ComponentDict]: ...


def to_python(
    obj: AnyComponent | Sequence[AnyComponent],
) -> ComponentDict | Sequence[ComponentDict]:
    """
    Convert back from Python to base types, suitable for JSON serialization.
    """
    return msgspec.to_builtins(obj, enc_hook=enc_hook)
