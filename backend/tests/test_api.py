import asyncio
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import api, database
from app.api import get_db
from app.main import app as fastapi_app
from app.models import Base


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test-profile.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    test_sessions = sessionmaker(autoflush=False, bind=engine)
    monkeypatch.setattr(database, "engine", engine)

    def override_get_db():
        session = test_sessions()
        try:
            yield session
        finally:
            session.close()

    fastapi_app.dependency_overrides[get_db] = override_get_db
    with TestClient(fastapi_app) as test_client:
        yield test_client
    fastapi_app.dependency_overrides.clear()
    engine.dispose()


def _raw_reports(now: datetime, tempo: bool = False):
    observed = now.strftime("%d%H%M")
    issued = now.strftime("%d%H%M")
    valid_start = (now - timedelta(hours=1)).strftime("%d%H")
    valid_end = (now + timedelta(hours=12)).strftime("%d%H")
    taf = f"TAF KAAA {issued}Z {valid_start}/{valid_end} 00000KT P6SM SKC"
    if tempo:
        tempo_start = (now + timedelta(hours=1)).strftime("%d%H")
        tempo_end = (now + timedelta(hours=2)).strftime("%d%H")
        taf += f" TEMPO {tempo_start}/{tempo_end} 2SM OVC005"
    return {
        "rawOb": f"KAAA {observed}Z 00000KT 10SM CLR 10/05 A2992",
        "obsTime": now.timestamp(),
    }, {"rawTAF": taf}


def _valid_profile():
    today = date.today()
    return {
        "flight_review_date": date(today.year - 1, 1, 1),
        "medical_expiry": today + timedelta(days=60),
    }


def test_clear_weather_and_current_currency_can_return_go(client, monkeypatch):
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    metar, taf = _raw_reports(now)
    monkeypatch.setattr(
        api,
        "fetch_weather",
        lambda icao, kind, client: _async_result([metar] if kind == "metar" else [taf]),
    )
    profile = _valid_profile()
    response = client.put("/api/profile", json={
        "flight_review_date": profile["flight_review_date"].isoformat(),
        "medical_expiry": profile["medical_expiry"].isoformat(),
    })
    assert response.status_code == 200
    response = client.post("/api/briefing", json={
        "departure": "AAA",
        "destination": "KAAA",
        "window_hours": 2,
    })
    assert response.status_code == 200
    result = response.json()
    assert result["verdict"] == "GO"
    assert result["airport_details"][0]["taf_periods"]
    assert result["airport_details"][0]["decoded"]["ceiling_known"] is True


async def _async_result(value):
    return value, None


def test_overlapping_tempo_is_evaluated_and_can_block_go(client, monkeypatch):
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    metar, taf = _raw_reports(now, tempo=True)
    monkeypatch.setattr(
        api,
        "fetch_weather",
        lambda icao, kind, client: _async_result([metar] if kind == "metar" else [taf]),
    )
    profile = _valid_profile()
    client.put("/api/profile", json={
        "flight_review_date": profile["flight_review_date"].isoformat(),
        "medical_expiry": profile["medical_expiry"].isoformat(),
    })
    result = client.post("/api/briefing", json={
        "departure": "KAAA",
        "destination": "KAAA",
        "window_hours": 2,
    }).json()
    assert result["verdict"] == "NO-GO"
    assert any(period["type"] == "TEMPO" and period["status"] == "NO-GO"
               for period in result["airport_details"][0]["taf_periods"])


def test_missing_weather_returns_unable_to_assess_not_error(client, monkeypatch):
    monkeypatch.setattr(api, "fetch_weather", lambda icao, kind, client: _async_result([]))
    result = client.post("/api/briefing", json={
        "departure": "KAAA",
        "destination": "KBBB",
        "window_hours": 2,
    })
    assert result.status_code == 200
    assert result.json()["verdict"] == "UNABLE TO ASSESS"


def test_stale_metar_returns_unable_to_assess(client, monkeypatch):
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    metar, taf = _raw_reports(now)
    metar["obsTime"] = (now - timedelta(minutes=91)).timestamp()
    monkeypatch.setattr(
        api,
        "fetch_weather",
        lambda icao, kind, client: _async_result([metar] if kind == "metar" else [taf]),
    )
    profile = _valid_profile()
    client.put("/api/profile", json={
        "flight_review_date": profile["flight_review_date"].isoformat(),
        "medical_expiry": profile["medical_expiry"].isoformat(),
    })
    result = client.post("/api/briefing", json={
        "departure": "KAAA",
        "destination": "KAAA",
        "window_hours": 2,
    }).json()
    assert result["verdict"] == "UNABLE TO ASSESS"
    assert any(
        "METAR is" in reason and "minutes old (maximum age 90 minutes)" in reason
        for reason in result["reasons"]
    )


def test_expired_review_blocks_go_but_due_soon_medical_warns(client, monkeypatch):
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    metar, taf = _raw_reports(now)
    monkeypatch.setattr(
        api,
        "fetch_weather",
        lambda icao, kind, client: _async_result([metar] if kind == "metar" else [taf]),
    )
    today = date.today()
    response = client.put("/api/profile", json={
        "flight_review_date": date(today.year - 3, 1, 1).isoformat(),
        "medical_expiry": (today + timedelta(days=20)).isoformat(),
    })
    assert response.status_code == 200
    result = client.post("/api/briefing", json={
        "departure": "KAAA",
        "destination": "KAAA",
        "window_hours": 2,
    }).json()
    assert result["verdict"] == "NO-GO"
    assert "Flight review expired" in " ".join(result["reasons"])
    assert any("Medical expires in 20 days" == warning for warning in result["warnings"])


def test_night_currency_is_not_required_without_passengers(client, monkeypatch):
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    metar, taf = _raw_reports(now)
    monkeypatch.setattr(
        api,
        "fetch_weather",
        lambda icao, kind, client: _async_result([metar] if kind == "metar" else [taf]),
    )
    profile = _valid_profile()
    client.put("/api/profile", json={
        "flight_review_date": profile["flight_review_date"].isoformat(),
        "medical_expiry": profile["medical_expiry"].isoformat(),
    })
    result = client.post("/api/briefing", json={
        "departure": "KAAA",
        "destination": "KAAA",
        "window_hours": 2,
        "night": True,
        "passengers": False,
    }).json()
    assert result["verdict"] == "GO"
    night = next(item for item in result["currency_items"] if item["item"] == "Night currency")
    assert night["status"] == "NOT REQUIRED"


def test_weather_fetches_for_both_airports_run_concurrently(client, monkeypatch):
    state = {"calls": 0, "started": None}

    async def concurrent_fetch(icao, kind, http_client):
        state["calls"] += 1
        if state["started"] is None:
            state["started"] = asyncio.Event()
        if state["calls"] == 4:
            state["started"].set()
        await asyncio.wait_for(state["started"].wait(), timeout=1)
        return [], f"No {kind} report for {icao}"

    monkeypatch.setattr(api, "fetch_weather", concurrent_fetch)
    response = client.post("/api/briefing", json={
        "departure": "KAAA",
        "destination": "KBBB",
        "window_hours": 2,
    })
    assert response.status_code == 200
    assert state["calls"] == 4


def test_invalid_airport_is_rejected(client):
    response = client.post("/api/briefing", json={
        "departure": "12A",
        "destination": "KAAA",
        "window_hours": 2,
    })
    assert response.status_code == 422
