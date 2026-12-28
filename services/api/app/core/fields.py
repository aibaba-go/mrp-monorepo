"""Types of request fields that several modules use."""

from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        max_length=254,
        pattern=r"^[^@\s\x00-\x1f]+@[^@\s\x00-\x1f]+\.[^@\s\x00-\x1f]+$",
    ),
    AfterValidator(str.lower),
]
Name = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
# The rules for a new password are checked in core/credentials.py, which names the reason.
Password = Annotated[str, Field(max_length=1000)]


class InvitationLink(BaseModel):
    link: str = Field(description="Shown only now; it cannot be read again")
    email_sent: bool = Field(description="False: mail is not configured, or it failed")
