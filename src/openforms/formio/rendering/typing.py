from typing import TypedDict


class SubmissionAttachmentData(TypedDict):
    url: str
    size: int
    original_name: str
    display_name: str
