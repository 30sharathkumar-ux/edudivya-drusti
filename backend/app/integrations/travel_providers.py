"""Multi-mode travel provider adapters (SerpApi, optional Google Routes, optional Amadeus).

Never scrapes booking websites and never invents fares, schedules, or booking links.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any

import httpx

from app.core.config import settings
from app.integrations.flight_provider import TRAVEL_CLASS_CODES
from app.integrations.serpapi_client import ProviderError, ProviderNotConfigured, SerpApiClient
from app.schemas.travel import ProviderStatus, TravelLeg, TravelOption, TravelSearchRequest
from app.utils.normalization import CITY_TO_IATA, resolve_airport, to_utc_iso

logger = logging.getLogger(__name__)

_CURRENCY_SYMBOLS = {
    "₹": "INR",
    "rs": "INR",
    "inr": "INR",
    "$": "USD",
    "usd": "USD",
    "€": "EUR",
    "eur": "EUR",
    "£": "GBP",
    "gbp": "GBP",
}


def resolve_city_iata(place: str) -> str | None:
    """Resolve an exact city/code or comma-separated locality (e.g. 'Kankarbagh, Patna' -> 'PAT')."""

    direct = resolve_airport(place)
    if direct:
        return direct
    for part in reversed([p.strip().lower() for p in place.split(",") if p.strip()]):
        if part in CITY_TO_IATA:
            return CITY_TO_IATA[part]
        for city, code in CITY_TO_IATA.items():
            if len(city) >= 4 and re.search(rf"\b{re.escape(city)}\b", part):
                return code
    return None


def format_duration(minutes: int | None) -> str | None:
    if minutes is None or minutes < 0:
        return None
    hours, mins = divmod(int(minutes), 60)
    if hours and mins:
        return f"{hours}h {mins}m"
    if hours:
        return f"{hours}h"
    return f"{mins}m"


def parse_cost_object(cost: Any, fallback_currency: str = "INR") -> tuple[float | None, str | None, str | None]:
    """Extract a reliable numeric fare, ISO currency, and raw cost note from a provider cost field."""

    if isinstance(cost, (int, float)) and cost > 0:
        return round(float(cost), 2), fallback_currency, None
    if not isinstance(cost, dict):
        return None, None, None

    currency = str(cost.get("currency") or "").strip().upper() or None
    text = str(cost.get("text") or "").strip()

    for key in ("amount", "value", "units"):
        val = cost.get(key)
        if isinstance(val, (int, float)) and val > 0:
            nanos = cost.get("nanos")
            amount = float(val) + (float(nanos) / 1e9 if isinstance(nanos, (int, float)) else 0.0)
            return round(amount, 2), currency or fallback_currency, text or None

    if not text:
        return None, None, None

    if not currency:
        lowered = text.lower()
        for sym, iso in _CURRENCY_SYMBOLS.items():
            if sym in lowered:
                currency = iso
                break

    nums = [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)]
    nums = [n for n in nums if n > 0]
    if not nums:
        return None, None, text
    if len(nums) >= 2:
        # Midpoint of an explicit provider range (e.g. "$15 - $20" rideshare estimate)
        return round((nums[0] + nums[1]) / 2.0, 2), currency or fallback_currency, text
    return round(nums[0], 2), currency or fallback_currency, text


def _safe_url(value: Any) -> str | None:
    if isinstance(value, str) and value.strip().startswith(("http://", "https://")):
        return value.strip()
    return None


class AmadeusTravelClient:
    """Optional official Amadeus Self-Service Flights & Transfers client."""

    def __init__(
        self,
        client_id: str | None = None,
        client_secret: str | None = None,
        env: str | None = None,
        timeout: int = 20,
    ) -> None:
        self.client_id = settings.amadeus_client_id if client_id is None else client_id
        self.client_secret = settings.amadeus_client_secret if client_secret is None else client_secret
        resolved_env = (settings.amadeus_env if env is None else env).strip().lower()
        self.base_url = (
            "https://api.amadeus.com" if resolved_env == "production" else "https://test.api.amadeus.com"
        )
        self.timeout = timeout
        self._token: str | None = None
        self._token_expires_at: float = 0.0

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    def _get_token(self) -> str:
        if self._token and time.monotonic() < self._token_expires_at - 30:
            return self._token
        response = httpx.post(
            f"{self.base_url}/v1/security/oauth2/token",
            data={
                "grant_type": "client_credentials",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=self.timeout,
        )
        if response.status_code >= 400:
            raise ProviderError(
                f"Amadeus auth HTTP {response.status_code}",
                retryable=response.status_code >= 500,
                provider="amadeus",
            )
        data = response.json()
        token = data.get("access_token")
        if not token:
            raise ProviderError("Amadeus auth did not return an access_token", provider="amadeus")
        self._token = str(token)
        self._token_expires_at = time.monotonic() + float(data.get("expires_in") or 1799)
        return self._token

    def search_flights(
        self,
        origin_iata: str,
        dest_iata: str,
        req: TravelSearchRequest,
    ) -> list[TravelOption]:
        if not self.configured:
            raise ProviderNotConfigured(
                "AMADEUS_CLIENT_ID and AMADEUS_CLIENT_SECRET are not configured",
                provider="amadeus",
            )
        token = self._get_token()
        params: dict[str, Any] = {
            "originLocationCode": origin_iata,
            "destinationLocationCode": dest_iata,
            "departureDate": req.departure_date.isoformat(),
            "adults": req.travelers,
            "currencyCode": req.currency,
            "max": 5,
        }
        if req.return_date:
            params["returnDate"] = req.return_date.isoformat()
        if req.travel_class:
            params["travelClass"] = req.travel_class.upper()

        response = httpx.get(
            f"{self.base_url}/v2/shopping/flight-offers",
            params=params,
            headers={"Authorization": f"Bearer {token}"},
            timeout=self.timeout,
        )
        if response.status_code >= 400:
            raise ProviderError(
                f"Amadeus flight offers HTTP {response.status_code}",
                retryable=response.status_code >= 500,
                provider="amadeus",
            )
        payload = response.json()
        now_iso = to_utc_iso()
        options: list[TravelOption] = []
        for idx, offer in enumerate(payload.get("data") or []):
            price_obj = offer.get("price") or {}
            try:
                fare = float(price_obj.get("grandTotal") or price_obj.get("total"))
            except (TypeError, ValueError):
                continue
            currency = str(price_obj.get("currency") or req.currency)
            itineraries = offer.get("itineraries") or []
            outbound = itineraries[0] if itineraries else {}
            segments = outbound.get("segments") or []
            first_seg = segments[0] if segments else {}
            last_seg = segments[-1] if segments else {}
            dep = (first_seg.get("departure") or {}).get("at")
            arr = (last_seg.get("arrival") or {}).get("at")
            dur_mins = _parse_iso_duration_minutes(outbound.get("duration"))
            carriers = list(dict.fromkeys(s.get("carrierCode") for s in segments if s.get("carrierCode")))
            stops = max(len(segments) - 1, 0) if segments else None
            leg = TravelLeg(
                mode="flight",
                provider="Amadeus Flight Offers",
                operator=", ".join(carriers) or None,
                route=f"{origin_iata} → {dest_iata}",
                departure_time=dep,
                arrival_time=arr,
                duration_minutes=dur_mins,
                duration_text=format_duration(dur_mins),
                stops=stops,
                fare=round(fare, 2),
                currency=currency,
                booking_url=None,
                retrieved_at=now_iso,
                notes="Amadeus offer quote; book through airline or OTA",
            )
            options.append(
                TravelOption(
                    id=f"flight-amadeus-{idx + 1}",
                    mode="flight",
                    provider="Amadeus Flight Offers",
                    route=f"{origin_iata} → {dest_iata}",
                    departure_time=dep,
                    arrival_time=arr,
                    duration_minutes=dur_mins,
                    duration_text=format_duration(dur_mins),
                    stops_or_transfers=stops,
                    fare=round(fare, 2),
                    fare_complete=True,
                    currency=currency,
                    booking_url=None,
                    retrieved_at=now_iso,
                    legs=[leg],
                    watch_rule=_build_flight_watch_rule(origin_iata, dest_iata, req, fare, currency),
                )
            )
        return options


def _parse_iso_duration_minutes(iso_dur: Any) -> int | None:
    if not isinstance(iso_dur, str):
        return None
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?", iso_dur.strip().upper())
    if not m:
        return None
    hours = int(m.group(1) or 0)
    mins = int(m.group(2) or 0)
    return hours * 60 + mins


def _build_flight_watch_rule(
    origin_iata: str,
    dest_iata: str,
    req: TravelSearchRequest,
    fare: float,
    currency: str,
) -> dict[str, Any]:
    return {
        "watch_type": "flight",
        "origin": origin_iata,
        "destination": dest_iata,
        "travel_date": req.departure_date.isoformat(),
        "return_date": req.return_date.isoformat() if req.return_date else None,
        "condition": "below",
        "target_price": max(1, round(fare)),
        "currency": currency,
        "travel_class": req.travel_class,
        "passengers": req.travelers,
    }


class GoogleRoutesClient:
    """Optional official Google Maps Routes API (computeRoutes) client."""

    URL = "https://routes.googleapis.com/directions/v2:computeRoutes"

    def __init__(self, api_key: str | None = None, timeout: int = 20) -> None:
        self.api_key = settings.google_maps_api_key if api_key is None else api_key
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def fetch_routes(
        self,
        origin: str,
        destination: str,
        *,
        mode: str,  # "train" | "bus" | "cab"
        currency: str = "INR",
    ) -> list[TravelOption]:
        if not self.configured:
            raise ProviderNotConfigured(
                "GOOGLE_MAPS_API_KEY is not configured", provider="google_maps"
            )
        travel_mode = "DRIVE" if mode == "cab" else "TRANSIT"
        body: dict[str, Any] = {
            "origin": {"address": origin},
            "destination": {"address": destination},
            "travelMode": travel_mode,
            "computeAlternativeRoutes": True,
        }
        if travel_mode == "TRANSIT":
            body["transitPreferences"] = {
                "allowedTravelModes": ["RAIL", "TRAIN", "SUBWAY"] if mode == "train" else ["BUS"]
            }

        field_mask = (
            "routes.duration,routes.distanceMeters,routes.description,"
            "routes.localizedValues,routes.travelAdvisory.transitFare"
        )
        response = httpx.post(
            self.URL,
            json=body,
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": self.api_key,
                "X-Goog-FieldMask": field_mask,
            },
            timeout=self.timeout,
        )
        if response.status_code >= 400:
            raise ProviderError(
                f"Google Routes HTTP {response.status_code}: {response.text[:160]}",
                retryable=response.status_code >= 500,
                provider="google_maps",
            )
        data = response.json()
        now_iso = to_utc_iso()
        options: list[TravelOption] = []
        for idx, route in enumerate(data.get("routes") or []):
            dur_str = str(route.get("duration") or "")
            secs = int(dur_str.rstrip("s")) if dur_str.endswith("s") and dur_str[:-1].isdigit() else None
            dur_mins = max(1, round(secs / 60)) if secs is not None else None
            fare_obj = (route.get("travelAdvisory") or {}).get("transitFare")
            fare, fare_curr, raw_cost = parse_cost_object(fare_obj, currency)
            maps_url = (
                "https://www.google.com/maps/dir/?api=1"
                f"&origin={httpx.QueryParams({'o': origin})['o']}"
                f"&destination={httpx.QueryParams({'d': destination})['d']}"
                f"&travelmode={'driving' if mode == 'cab' else 'transit'}"
            )
            leg = TravelLeg(
                mode=mode,  # type: ignore[arg-type]
                provider="Google Maps Routes API",
                operator=route.get("description") or None,
                route=f"{origin} → {destination}",
                duration_minutes=dur_mins,
                duration_text=format_duration(dur_mins),
                stops=None,
                fare=fare,
                currency=fare_curr or currency,
                booking_url=maps_url,
                retrieved_at=now_iso,
                notes=raw_cost or ("Fare unavailable from provider" if fare is None else None),
            )
            options.append(
                TravelOption(
                    id=f"{mode}-gmaps-{idx + 1}",
                    mode=mode,  # type: ignore[arg-type]
                    provider="Google Maps Routes API",
                    route=f"{origin} → {destination}",
                    duration_minutes=dur_mins,
                    duration_text=format_duration(dur_mins),
                    stops_or_transfers=None,
                    fare=fare,
                    cab_fare=fare if mode == "cab" else None,
                    fare_complete=fare is not None,
                    currency=fare_curr or currency,
                    booking_url=maps_url,
                    retrieved_at=now_iso,
                    legs=[leg],
                )
            )
        return options


class SerpApiTravelAdapter:
    """Multi-mode search adapter backed by SerpApi (Google Flights & Google Maps Directions)."""

    def __init__(
        self,
        serp_client: SerpApiClient | None = None,
        amadeus_client: AmadeusTravelClient | None = None,
        google_routes_client: GoogleRoutesClient | None = None,
    ) -> None:
        self.serp = serp_client or SerpApiClient()
        self.amadeus = amadeus_client or AmadeusTravelClient()
        self.google_routes = google_routes_client or GoogleRoutesClient()

    def fetch_flights(self, req: TravelSearchRequest) -> tuple[list[TravelOption], ProviderStatus]:
        origin_iata = resolve_city_iata(req.origin)
        dest_iata = resolve_city_iata(req.destination)
        if not origin_iata or not dest_iata:
            return [], ProviderStatus(
                provider="Google Flights (SerpApi)",
                mode="flight",
                status="no_results",
                detail=f"Could not map '{req.origin}' or '{req.destination}' to an airport IATA code.",
            )
        if origin_iata == dest_iata:
            return [], ProviderStatus(
                provider="Google Flights (SerpApi)",
                mode="flight",
                status="no_results",
                detail="Origin and destination share the same airport code.",
            )

        if not self.serp.configured:
            if self.amadeus.configured:
                try:
                    opts = self.amadeus.search_flights(origin_iata, dest_iata, req)
                    return opts, ProviderStatus(
                        provider="Amadeus Flight Offers",
                        mode="flight",
                        status="available" if opts else "no_results",
                        detail=f"Found {len(opts)} flight option(s)" if opts else "No flight offers returned",
                    )
                except ProviderError as exc:
                    return [], ProviderStatus(
                        provider="Amadeus Flight Offers",
                        mode="flight",
                        status="error",
                        detail=exc.message,
                    )
            return [], ProviderStatus(
                provider="Google Flights (SerpApi)",
                mode="flight",
                status="missing_credentials",
                detail="SERPAPI_API_KEY (or AMADEUS_CLIENT_ID / AMADEUS_CLIENT_SECRET) is required for live flights.",
                required_env_vars=["SERPAPI_API_KEY"],
            )

        params: dict[str, Any] = {
            "departure_id": origin_iata,
            "arrival_id": dest_iata,
            "outbound_date": req.departure_date.isoformat(),
            "type": 2,
            "currency": req.currency,
            "hl": "en",
            "gl": "in",
            "adults": req.travelers,
        }
        if req.return_date:
            params["type"] = 1
            params["return_date"] = req.return_date.isoformat()
        if req.travel_class and req.travel_class in TRAVEL_CLASS_CODES:
            params["travel_class"] = TRAVEL_CLASS_CODES[req.travel_class]

        try:
            data = self.serp.search("google_flights", params)
        except ProviderError as exc:
            return [], ProviderStatus(
                provider="Google Flights (SerpApi)",
                mode="flight",
                status="error",
                detail=exc.message,
            )

        now_iso = to_utc_iso()
        flights_url = _safe_url((data.get("search_metadata") or {}).get("google_flights_url"))
        raw_options = list(data.get("best_flights") or []) + list(data.get("other_flights") or [])
        options: list[TravelOption] = []

        for idx, item in enumerate(raw_options):
            price = item.get("price")
            if not isinstance(price, (int, float)):
                continue
            legs_raw = item.get("flights") or []
            airlines = list(dict.fromkeys(leg.get("airline") for leg in legs_raw if leg.get("airline")))
            flight_nums = [leg.get("flight_number") for leg in legs_raw if leg.get("flight_number")]
            first_leg = legs_raw[0] if legs_raw else {}
            last_leg = legs_raw[-1] if legs_raw else {}
            dep_airport = first_leg.get("departure_airport") or {}
            arr_airport = last_leg.get("arrival_airport") or {}
            dep_time = dep_airport.get("time")
            arr_time = arr_airport.get("time")
            duration_mins = item.get("total_duration")
            dur_int = int(duration_mins) if isinstance(duration_mins, (int, float)) else None
            stops = max(len(legs_raw) - 1, 0) if legs_raw else None
            fare = round(float(price), 2)
            operator = ", ".join(airlines) if airlines else "Airline"
            if flight_nums:
                operator = f"{operator} ({', '.join(flight_nums)})"
            leg = TravelLeg(
                mode="flight",
                provider="Google Flights (SerpApi)",
                operator=operator,
                route=f"{dep_airport.get('id') or origin_iata} → {arr_airport.get('id') or dest_iata}",
                departure_time=dep_time,
                arrival_time=arr_time,
                duration_minutes=dur_int,
                duration_text=format_duration(dur_int),
                stops=stops,
                fare=fare,
                currency=req.currency,
                booking_url=flights_url,
                retrieved_at=now_iso,
                notes=f"Total quote for {req.travelers} traveler(s)",
            )
            options.append(
                TravelOption(
                    id=f"flight-{idx + 1}",
                    mode="flight",
                    provider="Google Flights (SerpApi)",
                    route=leg.route,
                    departure_time=dep_time,
                    arrival_time=arr_time,
                    duration_minutes=dur_int,
                    duration_text=format_duration(dur_int),
                    stops_or_transfers=stops,
                    fare=fare,
                    fare_complete=True,
                    currency=req.currency,
                    booking_url=flights_url,
                    retrieved_at=now_iso,
                    legs=[leg],
                    watch_rule=_build_flight_watch_rule(origin_iata, dest_iata, req, fare, req.currency),
                )
            )
            if len(options) >= 5:
                break

        return options, ProviderStatus(
            provider="Google Flights (SerpApi)",
            mode="flight",
            status="available" if options else "no_results",
            detail=f"Retrieved {len(options)} live flight option(s)" if options else "No live flights returned for this route/date.",
        )

    def fetch_directions(
        self,
        origin: str,
        destination: str,
        *,
        mode: str,  # "train" | "bus" | "cab"
        currency: str = "INR",
    ) -> tuple[list[TravelOption], ProviderStatus]:
        label = {
            "train": "Google Maps Transit · Rail (SerpApi)",
            "bus": "Google Maps Transit · Bus (SerpApi)",
            "cab": "Google Maps Driving / Cab (SerpApi)",
        }[mode]

        if not self.serp.configured:
            if self.google_routes.configured:
                try:
                    opts = self.google_routes.fetch_routes(
                        origin, destination, mode=mode, currency=currency
                    )
                    return opts, ProviderStatus(
                        provider="Google Maps Routes API",
                        mode=mode,
                        status="available" if opts else "no_results",
                        detail=f"Retrieved {len(opts)} {mode} option(s)" if opts else f"No {mode} routes found.",
                    )
                except ProviderError as exc:
                    return [], ProviderStatus(
                        provider="Google Maps Routes API",
                        mode=mode,
                        status="error",
                        detail=exc.message,
                    )
            return [], ProviderStatus(
                provider=label,
                mode=mode,
                status="missing_credentials",
                detail=f"SERPAPI_API_KEY (or GOOGLE_MAPS_API_KEY) is required for {mode} routes.",
                required_env_vars=["SERPAPI_API_KEY"],
            )

        params: dict[str, Any] = {
            "start_addr": origin,
            "end_addr": destination,
            "hl": "en",
            "gl": "in",
            "travel_mode": "0" if mode == "cab" else "3",
        }
        if mode in {"train", "bus"}:
            params["prefer"] = mode

        try:
            data = self.serp.search("google_maps_directions", params)
        except ProviderError as exc:
            if "hasn't returned any results" in exc.message.lower():
                return [], ProviderStatus(
                    provider=label,
                    mode=mode,
                    status="no_results",
                    detail=f"No {mode} route returned between {origin} and {destination}.",
                )
            return [], ProviderStatus(
                provider=label,
                mode=mode,
                status="error",
                detail=exc.message,
            )

        now_iso = to_utc_iso()
        maps_url = _safe_url((data.get("search_metadata") or {}).get("google_maps_directions_url"))
        directions = data.get("directions") or []
        options: list[TravelOption] = []

        for idx, direction in enumerate(directions):
            if not isinstance(direction, dict):
                continue
            trips = direction.get("trips") or []
            first_trip = trips[0] if trips and isinstance(trips[0], dict) else {}
            last_trip = trips[-1] if trips and isinstance(trips[-1], dict) else {}

            dur_secs = direction.get("duration")
            dur_mins = max(1, round(float(dur_secs) / 60)) if isinstance(dur_secs, (int, float)) else None
            dur_text = direction.get("formatted_duration") or format_duration(dur_mins)

            dep_time = direction.get("start_time") or first_trip.get("start_time")
            arr_time = direction.get("end_time") or last_trip.get("end_time")

            service_info = direction.get("service_run_by") or first_trip.get("service_run_by") or {}
            operator = service_info.get("name") if isinstance(service_info, dict) else None
            if not operator and direction.get("via"):
                operator = f"Via {direction['via']}"

            op_link = _safe_url(service_info.get("link")) if isinstance(service_info, dict) else None
            booking_url = op_link or maps_url

            cost_obj = direction.get("cost") or first_trip.get("cost")
            fare, fare_curr, raw_cost = parse_cost_object(cost_obj, currency)
            stops = None
            if trips:
                stops = max(len(trips) - 1, 0)
                if isinstance(first_trip.get("stops"), list):
                    stops = max(stops or 0, len(first_trip["stops"]))
            elif isinstance(direction.get("stops"), int):
                stops = direction["stops"]

            note_parts: list[str] = []
            if direction.get("formatted_distance") or direction.get("distance"):
                note_parts.append(str(direction.get("formatted_distance") or direction.get("distance")))
            if raw_cost:
                note_parts.append(f"Provider estimate: {raw_cost}")
            elif fare is None:
                note_parts.append(
                    "Fare not published by Google Maps for this route; check official operator link"
                )

            leg = TravelLeg(
                mode=mode,  # type: ignore[arg-type]
                provider=label,
                operator=operator,
                route=f"{origin} → {destination}",
                departure_time=dep_time,
                arrival_time=arr_time,
                duration_minutes=dur_mins,
                duration_text=dur_text,
                stops=stops,
                fare=fare,
                currency=fare_curr or currency,
                booking_url=booking_url,
                retrieved_at=now_iso,
                notes=" · ".join(note_parts) if note_parts else None,
            )
            options.append(
                TravelOption(
                    id=f"{mode}-{idx + 1}",
                    mode=mode,  # type: ignore[arg-type]
                    provider=label,
                    route=f"{origin} → {destination}",
                    departure_time=dep_time,
                    arrival_time=arr_time,
                    duration_minutes=dur_mins,
                    duration_text=dur_text,
                    stops_or_transfers=stops,
                    fare=fare,
                    cab_fare=fare if mode == "cab" else None,
                    fare_complete=fare is not None,
                    currency=fare_curr or currency,
                    booking_url=booking_url,
                    retrieved_at=now_iso,
                    legs=[leg],
                )
            )
            if len(options) >= 4:
                break

        return options, ProviderStatus(
            provider=label,
            mode=mode,
            status="available" if options else "no_results",
            detail=f"Retrieved {len(options)} {mode} route(s)" if options else f"No {mode} route returned for this trip.",
        )


travel_adapter = SerpApiTravelAdapter()
