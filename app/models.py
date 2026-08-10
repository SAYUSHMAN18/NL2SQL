from typing import Any

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1)


class AskResponse(BaseModel):
    question: str
    sql: str
    rows: list[dict[str, Any]]
    row_count: int
    chart_hint: str = "table"
    error: str | None = None


class FeedbackRequest(BaseModel):
    question: str
    sql: str
    verdict: str
    note: str | None = None