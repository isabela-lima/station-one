from typing import Literal

from pydantic import BaseModel


class Insight(BaseModel):
    id: str
    tone: Literal["good", "info", "warn"]
    title: str
    detail: str | None = None


class Insights(BaseModel):
    month: str
    items: list[Insight]
