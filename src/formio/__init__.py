"""
Formio component types integration layer.

The top-level formio package uses pure Python (no Django!) definitions and tools to work
with comonent types supported by Open Forms.
"""

from __future__ import annotations

from .base_component import Option, supports_multiple
from .components import (
    BSN,
    IBAN,
    AddressNL,
    AnyComponent,
    Checkbox,
    Children,
    Columns,
    Content,
    CosignV1,
    CosignV2,
    Currency,
    CustomerProfile,
    Date,
    DateTime,
    EditGrid,
    Email,
    Fieldset,
    File,
    LicensePlate,
    Map,
    NpFamilyMembers,
    Number,
    Partners,
    PhoneNumber,
    Postcode,
    Radio,
    Select,
    Selectboxes,
    Signature,
    SoftRequiredErrors,
    Textarea,
    TextField,
    Time,
)
from .datastructures import FormioConfig, FormioData
from .templating import get_template_trace_context
from .transforms import convert_component, convert_components, to_python
from .tree import InvalidFormioTree
from .typing import ComponentDict

# components are ordered as they are displayed in the formio builder UI
__all__ = [  # noqa: RUF022
    # Higher level Formio handling
    "FormioConfig",
    "FormioData",
    "InvalidFormioTree",
    # Components
    "AnyComponent",
    "ComponentDict",
    # General purpose functionality
    "Option",
    "supports_multiple",
    "convert_component",
    "convert_components",
    "to_python",
    "get_template_trace_context",
    # Form fields
    "TextField",
    "Email",
    "Date",
    "DateTime",
    "Time",
    "PhoneNumber",
    "Postcode",
    "File",
    "Textarea",
    "Number",
    "Checkbox",
    "Selectboxes",
    "Select",
    "Currency",
    "Radio",
    # Special fields
    "IBAN",
    "LicensePlate",
    "BSN",
    "Signature",
    "CosignV2",
    "AddressNL",
    "Partners",
    "Children",
    "Map",
    "EditGrid",
    "CustomerProfile",
    "NpFamilyMembers",
    "CosignV1",
    # Layout
    "Content",
    "Columns",
    "Fieldset",
    "SoftRequiredErrors",
]
