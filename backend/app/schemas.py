from datetime import date

from pydantic import BaseModel, Field


class ProfileUpdate(BaseModel):
    name: str = "Pilot"
    min_ceiling_ft: int = Field(default=3000, ge=500, le=20000)
    min_visibility_sm: float = Field(default=5.0, ge=0.0, le=30.0)
    max_wind_kt: int = Field(default=20, ge=0, le=100)
    max_gust_kt: int = Field(default=25, ge=0, le=150)
    max_crosswind_kt: int = Field(default=10, ge=0, le=100)
    marginal_buffer_pct: int = Field(default=10, ge=0, le=50)
    flight_review_date: date | None = None
    medical_expiry: date | None = None
    passenger_currency_date: date | None = None
    night_currency_date: date | None = None
    ifr_currency_date: date | None = None


class ProfileOut(ProfileUpdate):
    id: int

    model_config = {"from_attributes": True}


class BriefingRequest(BaseModel):
    departure: str = Field(min_length=3, max_length=4)
    destination: str = Field(min_length=3, max_length=4)
    window_hours: int = Field(default=2, ge=1, le=12)
    passengers: bool = False
    night: bool = False
    ifr: bool = False
