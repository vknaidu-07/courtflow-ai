import re
from pydantic import BaseModel, Field, field_validator

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class LoginRequest(BaseModel):
    employee_id: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=256)


class SignupRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=180)
    password: str = Field(min_length=8, max_length=256)
    designation: str = Field(default="Junior Assistant", max_length=80)
    court_unit: str = Field(default="Andhra Pradesh District Court", max_length=120)
    primary_section: str = Field(default="Establishment", max_length=80)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        clean = v.strip().lower()
        if not EMAIL_RE.match(clean):
            raise ValueError("Please enter a valid email address")
        return clean
