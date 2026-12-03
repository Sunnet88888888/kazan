from typing import Literal

from pydantic import BaseModel, Field


class Option(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    label: str = Field(max_length=300)


class Question(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    title: str = Field(max_length=1000)
    type: Literal["SINGLE_CHOICE", "MULTI_CHOICE", "TEXT"]
    required: bool = True
    options: list[Option] = Field(default_factory=list, max_length=30)


class SurveySchema(BaseModel):
    questions: list[Question] = Field(max_length=10)


class Criterion(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    type: Literal["TEXT_MIN_LENGTH", "ATTACHMENT_COUNT", "AI_VISUAL_CRITERION"]
    description: str = Field(default="", max_length=1000)
    required: bool = True
    min_length: int = Field(default=50, ge=10, le=2000)
    min_count: int = Field(default=1, ge=1, le=3)


class TaskDraft(BaseModel):
    title: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=3000)
    conditions: str = Field(default="", max_length=3000)
    category: Literal["ECOLOGY", "SURVEY", "VOLUNTEERING", "SPORT", "OTHER"] = "OTHER"
    location_type: Literal["ONLINE", "OFFLINE"] = "ONLINE"
    address: str = Field(default="", max_length=500)
    start_at: str | None = None
    deadline_at: str | None = None
    points: int | None = Field(default=None, strict=True, ge=1, le=1000)
    verification_mode: Literal["REPORT", "SURVEY", "QR"] = "REPORT"
    repeat_policy: Literal["ONCE"] = "ONCE"
    criteria: list[Criterion] = Field(default_factory=list, max_length=20)
    survey_schema: SurveySchema | None = None
    expected_version: int | None = None


class PublicUser(BaseModel):
    id: str
    login: str
    display_name: str
    role: Literal["resident", "organizer", "moderator"]
    organization_id: str | None


class WalletResponse(BaseModel):
    balance: int
    earned_total: int
    spent_total: int
