from openforms.utils.date import format_date_value

from .typing import StufBgIncompleteDateType


def normalize_date_of_birth(date_input: str | StufBgIncompleteDateType) -> str | None:
    """
    Return a valid date (str) or None depending on the data we retrieve.

    StUF-BG returns multiple types of date. The data we retrieve for the date may be
    incomplete so there are four different ways to see what data is missing (or not)
    from the date. The "indOnvolledigeDatum" is the attribute that defines that.

    "M": only year known
    "D": year/month known
    "J": date exists but no individual parts known
    "V": full date
    """
    if isinstance(date_input, str):
        # the date coming from the stuf_bg is of type '20200909' so we have to make it an
        # iso-8601 type
        return format_date_value(date_input)

    date_text = date_input.get("#text")
    return date_text if date_text else None
