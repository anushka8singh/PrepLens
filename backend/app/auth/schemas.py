from typing import Annotated
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
)

USERNAME_PATTERN = r"^[a-z0-9_]{3,30}$"


# SecretStr keeps the password out of logs and error messages.
class SignupRequest(BaseModel):
    # Lower case, so "Asha" and "asha" cannot be two different users.
    username: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, to_lower=True, pattern=r"^[A-Za-z0-9_]{3,30}$"
        ),
        Field(description="3 to 30 letters, numbers or underscores."),
    ]
    email: Annotated[EmailStr, AfterValidator(str.lower)]
    password: SecretStr = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    username: str = Field(max_length=200)
    password: SecretStr = Field(max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    email: str
