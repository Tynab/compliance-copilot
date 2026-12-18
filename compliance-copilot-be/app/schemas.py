import re
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Classification = Literal["internal", "confidential"]
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Department and role names are short identifiers such as "finance" or "procurement_manager".
ACL_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")


def normalize_email(value: str) -> str:
    email = value.strip().lower()
    if len(email) > 255 or not EMAIL_PATTERN.match(email):
        raise ValueError("Email không hợp lệ")
    return email


def normalize_acl_names(values: list[str], field: str) -> list[str]:
    names: list[str] = []
    for value in values:
        name = value.strip().lower()
        if not name:
            continue
        if not ACL_NAME_PATTERN.match(name):
            raise ValueError(f"{field} chỉ gồm chữ thường, số, '_' hoặc '-': {value!r}")
        if name not in names:
            names.append(name)
    if not names:
        raise ValueError(f"Cần ít nhất một giá trị cho {field}")
    if len(names) > 30:
        raise ValueError(f"Tối đa 30 giá trị cho {field}")
    return names


class TokenBody(BaseModel):
    """Older clients send the JWT in the body. New clients use the Authorization header."""

    token: str | None = Field(default=None, max_length=4096)


class LoginRequest(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return normalize_email(value)


class RegisterRequest(BaseModel):
    organization_name: str = Field(min_length=2, max_length=160)
    name: str = Field(min_length=2, max_length=160)
    email: str = Field(max_length=255)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def _password_fits_bcrypt(cls, value: str) -> str:
        # bcrypt reads only the first 72 bytes; a longer password would silently lose its tail.
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Mật khẩu tối đa 72 byte (khoảng 72 ký tự không dấu hoặc ít hơn nếu có dấu).")
        return value

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return normalize_email(value)

    @field_validator("organization_name", "name")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Cần ít nhất 2 ký tự")
        return value


class UserView(BaseModel):
    id: str
    name: str
    email: str
    organization_id: str
    department: str
    roles: list[str]


class DocumentView(BaseModel):
    id: str
    title: str
    original_filename: str | None
    source_type: str
    classification: str
    status: str
    status_message: str | None = None
    allowed_departments: list[str] | None = None
    allowed_roles: list[str] | None = None
    created_at: datetime


class AskRequest(TokenBody):
    question: str = Field(min_length=3, max_length=1000)

    @field_validator("question")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("Câu hỏi cần ít nhất 3 ký tự")
        return value


class IngestRequest(TokenBody):
    title: str = Field(min_length=3, max_length=255)
    content: str = Field(min_length=40, max_length=100_000)
    classification: Classification = "internal"
    allowed_departments: list[str] = Field(min_length=1, max_length=30)
    allowed_roles: list[str] = Field(min_length=1, max_length=30)

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("Tiêu đề cần ít nhất 3 ký tự")
        return value

    @field_validator("allowed_departments")
    @classmethod
    def _departments(cls, value: list[str]) -> list[str]:
        return normalize_acl_names(value, "allowed_departments")

    @field_validator("allowed_roles")
    @classmethod
    def _roles(cls, value: list[str]) -> list[str]:
        return normalize_acl_names(value, "allowed_roles")


class CitationView(BaseModel):
    document_id: str
    title: str
    classification: str
    excerpt: str
    score: float
    page_number: int | None = None


class SecureAnswer(BaseModel):
    answer: str
    citations: list[CitationView]
    answer_mode: Literal["generated", "extractive", "none"] = "extractive"


class SpendCheckRequest(TokenBody):
    supplier: str = Field(min_length=2, max_length=160)
    category: Literal["software", "marketing", "professional_services", "office", "travel"]
    # purchase_checks.amount_vnd is NUMERIC(14, 2).
    amount_vnd: Decimal = Field(gt=0, lt=Decimal("1000000000000"), decimal_places=2)
    contract_months: int = Field(ge=0, le=60)

    @field_validator("supplier")
    @classmethod
    def _supplier(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Tên nhà cung cấp cần ít nhất 2 ký tự")
        return value


class ApprovalStep(BaseModel):
    role: str
    reason: str


class SpendCheckResult(BaseModel):
    approvals: list[ApprovalStep]


class AuditView(BaseModel):
    created_at: str
    actor_email: str
    action: str
    resource: str
    outcome: str
