"""Tests for the multi-mode travel planner: normalization, mixing, sorting, Lyzr/BAND, and sharing."""

from __future__ import annotations

import json
from datetime import date, timedelta

from app.core.config import settings
from app.integrations.serpapi_client import SerpApiClient
from app.integrations.travel_providers import SerpApiTravelAdapter
from app.schemas.travel import TravelSearchRequest
from app.services import travel_service


class FakeTravelSerp(SerpApiClient):
    def __init__(self) -> None:
        super().__init__(api_key="test-serp-key")
        self.calls: list[tuple[str, dict]] = []

    def search(self, engine: str, params: dict | None = None, *, use_cache: bool = True) -> dict:
        p = dict(params or {})
        self.calls.append((engine, p))
        if engine == "google_flights":
            return {
                "search_metadata": {"google_flights_url": "https://www.google.com/travel/flights?flt=BLR.PAT"},
                "best_flights": [
                    {
                        "price": 5800,
                        "total_duration": 165,
                        "flights": [
                            {
                                "airline": "IndiGo",
                                "flight_number": "6E 621",
                                "departure_airport": {"id": "BLR", "time": "2027-01-15 08:10"},
                                "arrival_airport": {"id": "PAT", "time": "2027-01-15 10:55"},
                            }
                        ],
                    }
                ],
                "other_flights": [],
            }
        if engine == "google_maps_directions":
            mode = str(p.get("travel_mode"))
            prefer = p.get("prefer")
            start = str(p.get("start_addr", ""))
            if mode == "3" and prefer == "train":
                return {
                    "search_metadata": {"google_maps_directions_url": "https://www.google.com/maps/dir/BLR/PAT/train"},
                    "directions": [
                        {
                            "travel_mode": "Transit",
                            "duration": 144000,  # 40h
                            "formatted_duration": "40 hr",
                            "start_time": "10:00 AM",
                            "end_time": "02:00 AM (+2)",
                            "service_run_by": {
                                "name": "Indian Railways",
                                "link": "https://www.irctc.co.in/",
                            },
                            "trips": [{"stops": [{"name": "A"}, {"name": "B"}]}],
                        }
                    ],
                }
            if mode == "3" and prefer == "bus":
                return {
                    "search_metadata": {"google_maps_directions_url": "https://www.google.com/maps/dir/BLR/PAT/bus"},
                    "directions": [
                        {
                            "travel_mode": "Transit",
                            "duration": 158400,  # 44h
                            "formatted_duration": "44 hr",
                            "cost": {"text": "₹2,400", "currency": "INR"},
                            "service_run_by": {"name": "State Express"},
                        }
                    ],
                }
            if mode == "0":
                if "Airport" in start or "Railway Station" in start:
                    return {
                        "search_metadata": {"google_maps_directions_url": "https://www.google.com/maps/dir/hub/dest"},
                        "directions": [
                            {
                                "travel_mode": "Driving",
                                "duration": 1500,  # 25 mins
                                "formatted_duration": "25 mins",
                                "formatted_distance": "11 km",
                                "cost": {"text": "₹300 - ₹400", "currency": "INR", "type": "rideshare_estimate"},
                            }
                        ],
                    }
                return {
                    "search_metadata": {"google_maps_directions_url": "https://www.google.com/maps/dir/BLR/PAT/drive"},
                    "directions": [
                        {
                            "travel_mode": "Driving",
                            "duration": 115200,  # 32h
                            "formatted_duration": "32 hr",
                            "formatted_distance": "1,950 km",
                        }
                    ],
                }
        return {}


def test_multimode_search_normalizes_and_builds_mixed_with_cab_cost(client, user_a, monkeypatch):
    fake_adapter = SerpApiTravelAdapter(serp_client=FakeTravelSerp())
    monkeypatch.setattr(travel_service, "travel_adapter", fake_adapter)

    dep = (date.today() + timedelta(days=20)).isoformat()
    res = client.post(
        "/api/v1/travel/search",
        json={
            "origin": "Bengaluru",
            "destination": "Kankarbagh, Patna",
            "departure_date": dep,
            "travelers": 2,
            "budget": 6500,
            "currency": "INR",
            "modes": ["flight", "train", "bus", "cab", "mixed"],
            "preference": "best_fit",
        },
        headers=user_a["headers"],
    )
    assert res.status_code == 200, res.text
    body = res.json()

    modes = {o["mode"] for o in body["options"]}
    assert modes == {"flight", "train", "bus", "cab", "mixed"}

    # Flight + cab mixed option includes reliable cab cost (avg of 300-400 = 350) + flight (5800) = 6150
    flight_mixed = next(o for o in body["options"] if o["id"] == "mixed-flight-cab")
    assert flight_mixed["fare_complete"] is True
    assert flight_mixed["cab_fare"] == 350.0
    assert flight_mixed["fare"] == 6150.0
    assert flight_mixed["within_budget"] is True
    assert len(flight_mixed["legs"]) == 2
    assert flight_mixed["legs"][1]["mode"] == "cab"
    assert flight_mixed["booking_url"] == "https://www.google.com/travel/flights?flt=BLR.PAT"

    # Train + cab mixed option must NOT invent a train fare; cab_fare stays separate and fare is None
    train_mixed = next(o for o in body["options"] if o["id"] == "mixed-train-cab")
    assert train_mixed["fare_complete"] is False
    assert train_mixed["fare"] is None
    assert train_mixed["cab_fare"] == 350.0
    assert "cab" in train_mixed["tradeoff_summary"].lower()

    # Recommendations point to real options
    assert body["recommendations"]["cheapest_id"] == "bus-1"
    assert body["recommendations"]["fastest_id"] == "flight-1"
    assert body["tradeoff_explanation"]

    # Optional unconfigured providers list exact env vars
    missing = {ps["provider"]: ps["required_env_vars"] for ps in body["provider_statuses"] if ps["status"] == "missing_credentials"}
    assert "GOOGLE_MAPS_API_KEY" in missing["Google Maps Routes API"]
    assert "AMADEUS_CLIENT_ID" in missing["Amadeus Self-Service"]


def test_multimode_search_reports_missing_credentials_without_inventing_fares(client, user_a):
    dep = (date.today() + timedelta(days=10)).isoformat()
    res = client.post(
        "/api/v1/travel/search",
        json={
            "origin": "Bengaluru",
            "destination": "Patna",
            "departure_date": dep,
            "modes": ["flight", "train", "bus", "cab"],
        },
        headers=user_a["headers"],
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["options"] == []
    assert any("SERPAPI_API_KEY" in ps["required_env_vars"] for ps in body["provider_statuses"])


def test_travel_share_to_room_persists_and_broadcasts_over_websocket(client, user_a, user_b, monkeypatch):
    fake_adapter = SerpApiTravelAdapter(serp_client=FakeTravelSerp())
    monkeypatch.setattr(travel_service, "travel_adapter", fake_adapter)

    room = client.post("/api/v1/rooms", json={"name": "Trip Group"}, headers=user_a["headers"]).json()
    invite = client.post(f"/api/v1/rooms/{room['id']}/invite", headers=user_a["headers"]).json()
    client.post(f"/api/v1/rooms/join/{invite['invite_code']}", headers=user_b["headers"])

    dep = (date.today() + timedelta(days=15)).isoformat()
    search_res = client.post(
        "/api/v1/travel/search",
        json={"origin": "Bengaluru", "destination": "Patna", "departure_date": dep, "modes": ["flight"]},
        headers=user_a["headers"],
    ).json()
    opt = search_res["options"][0]

    with client.websocket_connect(f"/api/v1/ws/rooms/{room['id']}?token={user_b['token']}") as ws_b:
        assert ws_b.receive_json()["type"] == "connected"
        share_res = client.post(
            "/api/v1/travel/share",
            json={"room_id": room["id"], "option": opt, "note": "Looks good for morning arrival"},
            headers=user_a["headers"],
        )
        assert share_res.status_code == 201, share_res.text
        ws_event = ws_b.receive_json()
        assert ws_event["type"] == "message"
        payload = json.loads(ws_event["message"]["message_text"])
        assert payload["action"] == "travel_option"
        assert payload["travel_option"]["id"] == opt["id"]
        assert payload["results"][0]["url"] == "https://www.google.com/travel/flights?flt=BLR.PAT"


def test_travel_lyzr_verification_and_band_handoff(client, user_a, monkeypatch):
    fake_adapter = SerpApiTravelAdapter(serp_client=FakeTravelSerp())
    monkeypatch.setattr(travel_service, "travel_adapter", fake_adapter)
    monkeypatch.setattr(settings, "lyzr_enabled", True)
    monkeypatch.setattr(settings, "lyzr_api_key", "lyzr-k")
    monkeypatch.setattr(settings, "lyzr_agent_id", "lyzr-a")
    monkeypatch.setattr(settings, "band_enabled", True)
    monkeypatch.setattr(settings, "band_scout_agent_id", "s-id")
    monkeypatch.setattr(settings, "band_scout_api_key", "s-key")
    monkeypatch.setattr(settings, "band_verifier_agent_id", "v-id")
    monkeypatch.setattr(settings, "band_verifier_api_key", "v-key")
    monkeypatch.setattr(settings, "band_room_id", "band-room-1")

    async def fake_lyzr_verify(query, options):
        return {
            "best_fit_option_id": "flight-1",
            "fit_verified": True,
            "explanation": "Direct flight saves ~37h over rail and stays within ₹6,500 budget.",
            "warnings": [],
        }

    band_messages: list[str] = []

    class StubBand:
        configured = True

        async def send_travel_findings(self, room_id, summary_text, metadata):
            band_messages.append(summary_text)
            return {"ok": True}

    monkeypatch.setattr(travel_service.lyzr_client, "verify_travel_itineraries", fake_lyzr_verify)
    monkeypatch.setattr(travel_service, "get_scout_client", lambda: StubBand())
    monkeypatch.setattr(travel_service, "get_verifier_client", lambda: StubBand())

    dep = (date.today() + timedelta(days=15)).isoformat()
    res = client.post(
        "/api/v1/travel/search",
        json={
            "origin": "Bengaluru",
            "destination": "Patna",
            "departure_date": dep,
            "budget": 6500,
            "modes": ["flight", "train"],
            "verify_with_lyzr": True,
            "share_to_band": True,
        },
        headers=user_a["headers"],
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["lyzr_analysis"]["fit_verified"] is True
    assert body["lyzr_analysis"]["best_fit_option_id"] == "flight-1"
    assert body["band_shared"] is True
    assert len(band_messages) == 2
