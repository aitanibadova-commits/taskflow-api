from __future__ import annotations

from datetime import date, datetime
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from .models import Priority, Role, Status

T = TypeVar("T")


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- auth ----------------------------------------------------------------------

class RegisterIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def strong_enough(cls, v: str) -> str:
        if v.isdigit() or v.isalpha() or v.lower() in {"password", "12345678", "qwertyui"}:
            raise ValueError("password must mix letters and digits or symbols")
        return v


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class RefreshIn(BaseModel):
    refresh_token: str


class UserOut(ORM):
    id: int
    email: EmailStr
    name: str
    created_at: datetime


# --- projects --------------------------------------------------------------------

class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=5000)


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=5000)


class ProjectOut(ORM):
    id: int
    name: str
    description: str
    created_at: datetime
    role: Role | None = None


class MemberIn(BaseModel):
    email: EmailStr
    role: Role = Role.member

    @field_validator("role")
    @classmethod
    def no_second_owner(cls, v: Role) -> Role:
        if v == Role.owner:
            raise ValueError("ownership cannot be granted, only transferred")
        return v


class MemberOut(BaseModel):
    user_id: int
    email: EmailStr
    name: str
    role: Role


class ProjectStats(BaseModel):
    total: int
    by_status: dict[Status, int]
    by_priority: dict[Priority, int]
    overdue: int
    completion_rate: float


# --- tasks -----------------------------------------------------------------------

class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=20000)
    status: Status = Status.todo
    priority: Priority = Priority.medium
    assignee_id: int | None = None
    due_date: date | None = None


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=20000)
    status: Status | None = None
    priority: Priority | None = None
    assignee_id: int | None = None
    due_date: date | None = None


class TaskOut(ORM):
    id: int
    project_id: int
    title: str
    description: str
    status: Status
    priority: Priority
    assignee_id: int | None
    created_by_id: int | None
    due_date: date | None
    created_at: datetime
    updated_at: datetime


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


class CommentOut(ORM):
    id: int
    task_id: int
    author_id: int | None
    body: str
    created_at: datetime


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int
