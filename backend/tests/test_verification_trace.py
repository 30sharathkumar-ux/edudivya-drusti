"""Tests for BAND + Lyzr verification trace persistence, safety rules, and crash/redaction guards."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.core.config import settings
from app.integrations.lyzr_client import LyzrVerificationResult
from app.integrations.serpapi_client import ProviderError
from app.main import app
from app.models.watch import Watch
from app.services import monitoring_service, search_service, travel_service


def _seed_stock_watch(db, room_id: int, user_id: int) -> Watch:
    watch = Watch(
        room_id=room_id,
        created_by=user_id,
        watch_type="stock",
        rule_json={
            "watch_type": "stock",
            "symbol": "ITC",
            "exchange": "NSE",
            "condition": "absolute_change_greater_than",
            "threshold_percent": 2.0,
            "direction": "either",
        },
        status="active",
        check_interval=30,
    )
    db.add(watch)
    db.commit()
    db.refresh(watch)
    return watch


def test_verification_trace_persisted_and_exposed_on_alert(client, db, user_a, monkeypatch):
    room = client.post("/api/v1/rooms", json={"name": "Family Stocks"}).json()
    watch = _seed_stock_watch(db, room["id"], user_a["user"]["id"])

    monkeypatch.setattr(settings, "lyzr_enabled", True)
    monkeypatch.setattr(settings, "lyzr_api_key", "lyzr-test-key")
    monkeypatch.setattr(settings, "lyzr_agent_id", "lyzr-test-agent")
    monkeypatch.setattr(settings, "band_enabled", True)
    monkeypatch.setattr(settings, "band_scout_agent_id", "scout-id")
    monkeypatch.setattr(settings, "band_scout_api_key", "scout-key")
    monkeypatch.setattr(settings, "band_verifier_agent_id", "verifier-id")
    monkeypatch.setattr(settings, "band_verifier_api_key", "verifier-key")
    monkeypatch.setattr(settings, "band_room_id", "band-room-uuid")

    class FakeStockProvider:
        def fetch(self, _rule):
            return {
                "symbol": "ITC",
                "exchange": "NSE",
                "company_name": "ITC Limited",
                "current_price": 470.0,
                "previous_close": 485.0,
                "percent_change": -3.09,
                "absolute_change_percent": 3.09,
                "currency": "INR",
            }

    monkeypatch.setitem(monitoring_service.PROVIDERS, "stock", FakeStockProvider())
    monkeypatch.setattr(
        monitoring_service,
        "_research",
        lambda *_args, **_kwargs: (
            "ITC dropped after block trade.",
            [{"title": "Google Finance ITC:NSE", "url": "https://www.google.com/finance/quote/ITC:NSE?api_key=secret123"}],
            None,
        ),
    )

    class StubBand:
        configured = True

        async def send_scout_candidate(self, **_kwargs):
            return {
                "message_id": "band-msg-scout-1",
                "recipients": [{"handle": "30sharathkumar/divya-drusti-verifier"}],
                "latency_ms": 120,
            }

        async def send_verifier_result(self, **_kwargs):
            return {
                "message_id": "band-msg-verifier-1",
                "recipients": [{"handle": "30sharathkumar"}],
                "latency_ms": 110,
            }

    async def fake_verify(**_kwargs):
        return LyzrVerificationResult(
            status="verified",
            explanation="Confirmed -3.09% drop exceeds 2.0% threshold from Google Finance source.",
            source_evidence=[{"title": "Google Finance ITC:NSE", "url": "https://www.google.com/finance/quote/ITC:NSE?api_key=secret123"}],
            confidence=0.91,
            latency_ms=850,
        )

    monkeypatch.setattr(monitoring_service, "get_scout_client", lambda: StubBand())
    monkeypatch.setattr(monitoring_service, "get_verifier_client", lambda: StubBand())
    monkeypatch.setattr(monitoring_service.lyzr_client, "verify_observation", fake_verify)

    result = asyncio.run(monitoring_service.check_watch(db, watch, force=True))
    assert result["status"] == "ok"
    assert len(result["alerts_created"]) == 1
    alert_id = result["alerts_created"][0]

    alert_res = client.get(f"/api/v1/alerts/{alert_id}")
    assert alert_res.status_code == 200, alert_res.text
    alert_body = alert_res.json()
    assert alert_body["verification_status"] == "verified"
    actions = [step["action"] for step in alert_body["verification_trace"]]
    assert actions == [
        "evidence_collected",
        "scout_candidate_posted",
        "lyzr_verdict",
        "verifier_decision_posted",
    ]
    lyzr_step = next(s for s in alert_body["verification_trace"] if s["action"] == "lyzr_verdict")
    assert lyzr_step["latency_ms"] == 850
    assert lyzr_step["decision"] == "verified"
    # Credentials/query params must be stripped from trace URLs
    assert all("secret123" not in u for step in alert_body["verification_trace"] for u in step["source_urls"])


def test_needs_review_does_not_create_alert(client, db, user_a, monkeypatch):
    room = client.post("/api/v1/rooms", json={"name": "Family"}).json()
    watch = _seed_stock_watch(db, room["id"], user_a["user"]["id"])

    monkeypatch.setattr(settings, "lyzr_enabled", True)
    monkeypatch.setattr(settings, "lyzr_api_key", "lyzr-k")
    monkeypatch.setattr(settings, "lyzr_agent_id", "lyzr-a")
    monkeypatch.setattr(settings, "band_enabled", False)

    class FakeStockProvider:
        def fetch(self, _rule):
            return {"symbol": "ITC", "current_price": 470.0, "percent_change": -3.1, "absolute_change_percent": 3.1, "currency": "INR"}

    monkeypatch.setitem(monitoring_service.PROVIDERS, "stock", FakeStockProvider())
    monkeypatch.setattr(
        monitoring_service,
        "_research",
        lambda *_args, **_kwargs: ("Move noted.", [{"title": "Src", "url": "https://example.com/itc"}], None),
    )

    async def fake_needs_review(**_kwargs):
        return LyzrVerificationResult(
            status="needs_review",
            explanation="Timestamp could not be confirmed.",
            source_evidence=[],
            confidence=0.55,
            latency_ms=400,
        )

    monkeypatch.setattr(monitoring_service.lyzr_client, "verify_observation", fake_needs_review)

    result = asyncio.run(monitoring_service.check_watch(db, watch, force=True))
    assert result["alerts_created"] == []
    assert result["verification_decision"] == "needs_human_review"
    assert client.get("/api/v1/alerts").json() == []


def test_verified_without_evidence_downgraded_to_needs_review(client, db, user_a, monkeypatch):
    room = client.post("/api/v1/rooms", json={"name": "Family"}).json()
    watch = _seed_stock_watch(db, room["id"], user_a["user"]["id"])

    monkeypatch.setattr(settings, "lyzr_enabled", True)
    monkeypatch.setattr(settings, "lyzr_api_key", "lyzr-k")
    monkeypatch.setattr(settings, "lyzr_agent_id", "lyzr-a")
    monkeypatch.setattr(settings, "band_enabled", False)

    class FakeStockProvider:
        def fetch(self, _rule):
            return {"symbol": "ITC", "current_price": 470.0, "percent_change": -3.1, "absolute_change_percent": 3.1, "currency": "INR"}

    monkeypatch.setitem(monitoring_service.PROVIDERS, "stock", FakeStockProvider())
    monkeypatch.setattr(
        monitoring_service,
        "_research",
        lambda *_args, **_kwargs: ("Move noted.", [{"title": "Src", "url": "https://example.com/itc"}], None),
    )

    async def fake_verified_empty_evidence(**_kwargs):
        return LyzrVerificationResult(
            status="verified",
            explanation="Claimed verified with empty source list.",
            source_evidence=[],
            confidence=0.95,
            latency_ms=320,
        )

    monkeypatch.setattr(monitoring_service.lyzr_client, "verify_observation", fake_verified_empty_evidence)

    result = asyncio.run(monitoring_service.check_watch(db, watch, force=True))
    assert result["alerts_created"] == []
    assert result["verification_decision"] == "needs_human_review"
    guard_step = next(s for s in result["verification_trace"] if s["action"] == "evidence_rule_enforced")
    assert guard_step["status"] == "needs_review"


def test_travel_search_survives_single_provider_failure(client, monkeypatch):
    class PartialAdapter:
        def fetch_flights(self, _req):
            raise RuntimeError("SerpApi flight timeout https://serpapi.com/search?api_key=TOPSECRET")

        def fetch_directions(self, origin, destination, *, mode, currency="INR"):
            from app.schemas.travel import ProviderStatus, TravelLeg, TravelOption

            return [
                TravelOption(
                    id=f"{mode}-1",
                    mode=mode,
                    provider="Indian Railways / Maps",
                    route=f"{origin} → {destination}",
                    duration_minutes=900,
                    duration_text="15 hr",
                    fare=None,
                    currency=currency,
                    stops_or_transfers=1,
                    retrieved_at="2026-12-01T15:00:00Z",
                    booking_url="https://www.google.com/maps",
                    legs=[TravelLeg(mode=mode, provider="Google Maps", route=f"{origin} → {destination}", retrieved_at="2026-12-01T15:00:00Z")],
                )
            ], ProviderStatus(provider="Google Maps Directions", mode=mode, status="available", detail="Route ready")

    monkeypatch.setattr(travel_service, "travel_adapter", PartialAdapter())
    res = client.post(
        "/api/v1/travel/search",
        json={
            "origin": "Bengaluru",
            "destination": "Patna",
            "departure_date": (date.today() + timedelta(days=10)).isoformat(),
            "modes": ["flight", "train"],
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert len(body["options"]) == 1
    assert body["options"][0]["mode"] == "train"
    flight_status = next(ps for ps in body["provider_statuses"] if ps["mode"] == "flight")
    assert flight_status["status"] == "error"
    assert "TOPSECRET" not in flight_status["detail"]


def test_shopping_search_ignores_missing_prices(monkeypatch):
    monkeypatch.setattr(
        search_service,
        "_serp_search",
        lambda *_args, **_kwargs: {
            "shopping_results": [
                {"title": "Phone Case Bundle", "link": "https://shop.example/a", "source": "ShopA"},
                {"title": "Phone X 128GB", "link": "https://shop.example/b", "source": "ShopB", "extracted_price": 49999},
            ]
        },
    )
    res = search_service.search(
        "@DivyaDrishti phone under 60000",
        {"rule": {"watch_type": "topic", "source": "shopping", "mode": "price_below", "query": "phone", "target_price": 60000, "currency": "INR"}},
    )
    assert "49,999" in res["summary"]


def test_provider_error_redacts_query_params_in_response():
    @app.get("/_test_provider_error")
    def _boom():
        raise ProviderError("Failed calling https://serpapi.com/search.json?api_key=MY_SECRET&q=test", provider="serpapi")

    with TestClient(app) as c:
        res = c.get("/_test_provider_error")
    assert res.status_code == 503
    assert "MY_SECRET" not in res.text
    assert "https://serpapi.com/search.json" in res.json()["detail"]


def test_production_disables_localhost_ollama(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "llm_provider", "auto")
    monkeypatch.setattr(settings, "llm_api_key", "")
    monkeypatch.setattr(settings, "llm_base_url", "http://localhost:11434")

    assert settings.resolved_llm_provider == "disabled"
    assert settings.llm_configured is False
