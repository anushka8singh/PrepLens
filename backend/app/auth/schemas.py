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


# Lower case, so one address cannot have two accounts.
Email = Annotated[EmailStr, AfterValidator(str.lower)]
# SecretStr keeps the password out of logs and error messages.
NewPassword = Annotated[SecretStr, Field(min_length=8, max_length=128)]


class SignupRequest(BaseModel):
    # Lower case, so "Asha" and "asha" cannot be two different users.
    username: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, to_lower=True, pattern=r"^[A-Za-z0-9_]{3,30}$"
        ),
        Field(description="3 to 30 letters, numbers or underscores."),
    ]
    email: Email
    password: NewPassword


class LoginRequest(BaseModel):
    username: str = Field(max_length=200)
    password: SecretStr = Field(max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: Email


class ResetPasswordRequest(BaseModel):
    token: SecretStr = Field(max_length=200)
    password: NewPassword


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    email: str
