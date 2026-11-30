from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Correction(StrictModel):
    original: str
    corrected: str
    explanation_hi: str


class TutorReply(StrictModel):
    spoken_reply: str = Field(min_length=1, max_length=1800)
    correction: Correction | None
    learner_signal: Literal["successful", "struggling", "neutral"]
    evidence: str


class LearningSummary(StrictModel):
    overview: str
    practice: list[str] = Field(min_length=3, max_length=3)
    progress: str


class ClientMessage(StrictModel):
    type: Literal["turn", "cancel", "topic", "summary", "reset", "played", "retry_audio"]
    request_id: int = Field(ge=1)
    text: str = Field(default="", max_length=2000)
    audio: str = Field(default="", max_length=11_200_000)
    mime: str = Field(default="audio/webm", max_length=100)
    topic: str = Field(default="Everyday conversation", max_length=100)
    latency_ms: float | None = Field(default=None, ge=0, le=300_000)
