from datetime import date
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Profile(Base):
    __tablename__ = "profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, default="Pilot")
    min_ceiling_ft: Mapped[int] = mapped_column(Integer, default=3000)
    min_visibility_sm: Mapped[Decimal] = mapped_column(Numeric(4, 1), default=Decimal("5.0"))
    max_wind_kt: Mapped[int] = mapped_column(Integer, default=20)
    max_gust_kt: Mapped[int] = mapped_column(Integer, default=25)
    max_crosswind_kt: Mapped[int] = mapped_column(Integer, default=10)
    marginal_buffer_pct: Mapped[int] = mapped_column(Integer, default=10)
    flight_review_date: Mapped[date] = mapped_column(Date, nullable=True)
    medical_expiry: Mapped[date] = mapped_column(Date, nullable=True)
    passenger_currency_date: Mapped[date] = mapped_column(Date, nullable=True)
    night_currency_date: Mapped[date] = mapped_column(Date, nullable=True)
    ifr_currency_date: Mapped[date] = mapped_column(Date, nullable=True)
