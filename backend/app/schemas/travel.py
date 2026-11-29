"""Normalized request and response schemas for the multi-mode travel planner."""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.utils.normalization import utcnow

TravelMode = Literal["flight", "train", "bus", "cab", "mixed"]
LegMode = Literal["flight", "train", "bus", "cab"]
TravelPreference = Literal["best_fit", "cheapest", "fastest", "comfort", "fewer_transfers"]


class TravelSearchRequest(BaseModel):
    origin: str = Field(min_length=2, max_length=160)
    destination: str = Field(min_length=2, max_length=160)
    departure_date: date
    return_date: date | None = None
    travelers: int = Field(default=1, ge=1, le=9)
    budget: float | None = Field(default=None, gt=0)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    modes: list[TravelMode] = Field(
        default_factory=lambda: ["flight", "train", "bus", "cab", "mixed"],
        min_length=1,
    )
    preference: TravelPreference = "best_fit"
    travel_class: Literal["economy", "premium_economy", "business", "first"] | None = None
    room_id: int | None = Field(default=None, ge=1)
    verify_with_lyzr: bool = True
    share_to_band: bool = False

    @field_validator("origin", "destination")
    @classmethod
    def _clean_place(cls, value: str) -> str:
        cleaned = re.sub(r"\s+", " ", value).strip()
        if len(cleaned) < 2:
            raise ValueError("location must be at least 2 characters")
        return cleaned

    @field_validator("currency")
    @classmethod
    def _currency(cls, value: str) -> str:
        code = value.strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", code):
            raise ValueError("currency must be a 3-letter ISO code")
        return code

    @model_validator(mode="after")
    def _validate_trip(self) -> "TravelSearchRequest":
        if self.departure_date < utcnow().date():
            raise ValueError("departure_date must not be in the past")
        if self.return_date and self.return_date < self.departure_date:
            raise ValueError("return_date must be on or after departure_date")
        if self.origin.lower() == self.destination.lower():
            raise ValueError("origin and destination must differ")
        return self


class TravelLeg(BaseModel):
    mode: LegMode
    provider: str
    operator: str | None = None
    route: str
    departure_time: str | None = None
    arrival_time: str | None = None
    duration_minutes: int | None = None
    duration_text: str | None = None
    stops: int | None = None
    fare: float | None = None
    currency: str | None = None
    booking_url: str | None = None
    retrieved_at: str
    notes: str | None = None


class TravelOption(BaseModel):
    id: str
    mode: TravelMode
    provider: str
    is_mixed: bool = False
    route: str
    departure_time: str | None = None
    arrival_time: str | None = None
    duration_minutes: int | None = None
    duration_text: str | None = None
    stops_or_transfers: int | None = None
    fare: float | None = None
    cab_fare: float | None = None
    fare_complete: bool = False
    currency: str = "INR"
    booking_url: str | None = None
    retrieved_at: str
    legs: list[TravelLeg] = Field(default_factory=list)
    badges: list[str] = Field(default_factory=list)
    tradeoff_summary: str = ""
    within_budget: bool | None = None
    score: float = 0.0
    data_source_type: Literal["live"] = "live"
    watch_rule: dict[str, Any] | None = None


class ProviderStatus(BaseModel):
    provider: str
    mode: str
    status: Literal["available", "missing_credentials", "no_results", "error"]
    detail: str
    required_env_vars: list[str] = Field(default_factory=list)


class TravelRecommendations(BaseModel):
    cheapest_id: str | None = None
    fastest_id: str | None = None
    best_fit_id: str | None = None
    cheapest_summary: str | None = None
    fastest_summary: str | None = None
    best_fit_summary: str | None = None


class TravelSearchResponse(BaseModel):
    query: dict[str, Any]
    options: list[TravelOption]
    recommendations: TravelRecommendations
    tradeoff_explanation: str
    provider_statuses: list[ProviderStatus]
    lyzr_analysis: dict[str, Any] | None = None
    band_shared: bool = False
    retrieved_at: str


class TravelShareRequest(BaseModel):
    room_id: int = Field(ge=1)
    option: TravelOption
    note: str | None = Field(default=None, max_length=500)
    share_to_band: bool = False
