"""Multi-mode travel planner orchestration, mixed itineraries, tradeoff analysis, and room sharing."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.integrations.band_client import get_band_room_id, get_scout_client, get_verifier_client
from app.integrations.lyzr_client import lyzr_client
from app.integrations.travel_providers import (
    SerpApiTravelAdapter,
    format_duration,
    resolve_city_iata,
    travel_adapter,
)
from app.models.message import Message
from app.models.room import Room
from app.models.user import User
from app.schemas.room import MessageOut
from app.schemas.travel import (
    ProviderStatus,
    TravelLeg,
    TravelOption,
    TravelRecommendations,
    TravelSearchRequest,
    TravelSearchResponse,
    TravelShareRequest,
)
from app.services.ws_manager import ws_manager
from app.utils.normalization import format_money, to_utc_iso
from app.utils.validators import redact_text_urls

logger = logging.getLogger(__name__)


def _city_name(place: str) -> str:
    parts = [p.strip() for p in place.split(",") if p.strip()]
    return parts[-1] if parts else place.strip()


def _build_mixed_option(
    *,
    option_id: str,
    primary: TravelOption,
    transfer_leg: TravelLeg,
    transfer_buffer_mins: int,
    origin: str,
    destination: str,
    currency: str,
    retrieved_at: str,
) -> TravelOption:
    p_leg = primary.legs[0] if primary.legs else TravelLeg(
        mode=primary.mode if primary.mode != "mixed" else "train",  # type: ignore[arg-type]
        provider=primary.provider,
        route=primary.route,
        departure_time=primary.departure_time,
        arrival_time=primary.arrival_time,
        duration_minutes=primary.duration_minutes,
        duration_text=primary.duration_text,
        stops=primary.stops_or_transfers,
        fare=primary.fare,
        currency=primary.currency,
        booking_url=primary.booking_url,
        retrieved_at=primary.retrieved_at,
    )

    total_mins: int | None = None
    if primary.duration_minutes is not None and transfer_leg.duration_minutes is not None:
        total_mins = primary.duration_minutes + transfer_buffer_mins + transfer_leg.duration_minutes
    elif primary.duration_minutes is not None:
        total_mins = primary.duration_minutes + transfer_buffer_mins

    cab_fare = transfer_leg.fare
    if primary.fare is not None and cab_fare is not None:
        total_fare: float | None = round(primary.fare + cab_fare, 2)
        fare_complete = True
    else:
        total_fare = None
        fare_complete = False

    transfers = (primary.stops_or_transfers or 0) + 1
    transfer_note = f"Includes {transfer_buffer_mins}m interchange buffer before local cab leg."
    updated_transfer = transfer_leg.model_copy(
        update={"notes": f"{transfer_leg.notes + ' · ' if transfer_leg.notes else ''}{transfer_note}"}
    )

    return TravelOption(
        id=option_id,
        mode="mixed",
        provider=f"{primary.mode.title()} + Local Cab",
        is_mixed=True,
        route=f"{origin} → {destination} ({primary.mode} + cab)",
        departure_time=primary.departure_time,
        arrival_time=primary.arrival_time,
        duration_minutes=total_mins,
        duration_text=format_duration(total_mins),
        stops_or_transfers=transfers,
        fare=total_fare,
        cab_fare=cab_fare,
        fare_complete=fare_complete,
        currency=currency,
        booking_url=primary.booking_url or transfer_leg.booking_url,
        retrieved_at=retrieved_at,
        legs=[p_leg, updated_transfer],
        watch_rule=primary.watch_rule,
    )


def _score_option(opt: TravelOption, req: TravelSearchRequest, min_fare: float, min_dur: float) -> float:
    """Lower score is better when sorting by best_fit."""

    fare_norm = (opt.fare / min_fare) if (opt.fare is not None and min_fare > 0) else 2.8
    dur_norm = (opt.duration_minutes / min_dur) if (opt.duration_minutes is not None and min_dur > 0) else 2.5
    transfers = float(opt.stops_or_transfers or 0)
    comfort_bonus = {"flight": -0.15, "train": -0.05, "cab": -0.1, "bus": 0.1, "mixed": 0.05}.get(opt.mode, 0.0)
    budget_penalty = 1.5 if (opt.within_budget is False) else 0.0
    incomplete_penalty = 0.4 if not opt.fare_complete else 0.0

    if req.preference == "cheapest":
        return fare_norm * 3.0 + dur_norm * 0.4 + budget_penalty + incomplete_penalty
    if req.preference == "fastest":
        return dur_norm * 3.0 + fare_norm * 0.4 + transfers * 0.15
    if req.preference == "fewer_transfers":
        return transfers * 2.5 + dur_norm * 0.8 + fare_norm * 0.6 + budget_penalty
    if req.preference == "comfort":
        return comfort_bonus * 3.0 + transfers * 1.2 + dur_norm * 1.0 + fare_norm * 0.5 + budget_penalty
    # best_fit: balanced cost, time, transfers, budget fit, and complete pricing
    return fare_norm * 1.2 + dur_norm * 1.1 + transfers * 0.35 + budget_penalty + incomplete_penalty + comfort_bonus


def _describe_option_tradeoff(
    opt: TravelOption,
    cheapest: TravelOption | None,
    fastest: TravelOption | None,
    req: TravelSearchRequest,
) -> str:
    parts: list[str] = []
    if opt.is_mixed:
        primary_mode = opt.legs[0].mode if opt.legs else "transit"
        if opt.fare is not None and opt.cab_fare is not None:
            parts.append(
                f"Combines {primary_mode} with a last-mile cab ({format_money(opt.cab_fare, opt.currency)} cab included in {format_money(opt.fare, opt.currency)} total)."
            )
        elif opt.cab_fare is not None:
            primary_fare = opt.legs[0].fare if opt.legs else None
            if primary_fare is not None:
                parts.append(
                    f"{primary_mode.title()} fare {format_money(primary_fare, opt.currency)} + cab {format_money(opt.cab_fare, opt.currency)}."
                )
            else:
                parts.append(
                    f"Includes reliable cab transfer ({format_money(opt.cab_fare, opt.currency)}); {primary_mode} ticket fare not published by provider."
                )
        else:
            primary_fare = opt.legs[0].fare if opt.legs else None
            if primary_fare is not None:
                parts.append(
                    f"{primary_mode.title()} fare {format_money(primary_fare, opt.currency)}; last-mile cab fare unavailable from provider."
                )
            else:
                parts.append(f"Door-to-door {primary_mode} + cab route; live fares unavailable from provider.")
    elif opt.fare is not None:
        parts.append(f"Live fare {format_money(opt.fare, opt.currency)}.")
    else:
        parts.append("Schedule and route verified; live fare not returned by provider.")

    if opt.duration_text:
        if fastest and fastest.id == opt.id:
            parts.append(f"Fastest option at {opt.duration_text}.")
        elif fastest and fastest.duration_minutes and opt.duration_minutes and opt.duration_minutes > fastest.duration_minutes:
            extra = format_duration(opt.duration_minutes - fastest.duration_minutes)
            parts.append(f"Takes {extra} longer than fastest ({fastest.duration_text}).")
        else:
            parts.append(f"Total duration {opt.duration_text}.")

    if cheapest and cheapest.id == opt.id and opt.fare is not None:
        parts.append("Lowest complete fare found.")
    elif cheapest and cheapest.fare and opt.fare and opt.fare > cheapest.fare:
        diff = opt.fare - cheapest.fare
        parts.append(f"{format_money(diff, opt.currency)} more than cheapest.")

    if req.budget is not None and opt.within_budget is False and opt.fare is not None:
        parts.append(f"Exceeds {format_money(req.budget, req.currency)} budget.")
    elif req.budget is not None and opt.within_budget is True:
        parts.append("Fits within budget.")

    if opt.stops_or_transfers is not None and opt.stops_or_transfers > 0:
        label = "transfer" if opt.is_mixed or opt.mode in {"train", "bus"} else "stop"
        parts.append(f"{opt.stops_or_transfers} {label}{'s' if opt.stops_or_transfers != 1 else ''}.")
    elif opt.stops_or_transfers == 0:
        parts.append("Direct / nonstop.")

    return " ".join(parts)


def _overall_tradeoff_explanation(
    options: list[TravelOption],
    cheapest: TravelOption | None,
    fastest: TravelOption | None,
    best_fit: TravelOption | None,
    req: TravelSearchRequest,
) -> str:
    if not options:
        return (
            "No live multi-mode options were returned for this route. Check provider statuses below for missing credentials or route coverage."
        )
    sentences: list[str] = []
    if cheapest and cheapest.fare is not None:
        sentences.append(
            f"Cheapest priced option is {cheapest.mode} ({cheapest.provider}) at {format_money(cheapest.fare, cheapest.currency)}"
            + (f" in {cheapest.duration_text}." if cheapest.duration_text else ".")
        )
    if fastest and fastest.duration_text:
        fare_note = (
            f" at {format_money(fastest.fare, fastest.currency)}"
            if fastest.fare is not None
            else " (fare unavailable)"
        )
        sentences.append(f"Fastest option is {fastest.mode} ({fastest.provider}) taking {fastest.duration_text}{fare_note}.")
    if best_fit:
        sentences.append(
            f"Best fit for '{req.preference.replace('_', ' ')}' is {best_fit.mode} ({best_fit.route})"
            + (f" — {best_fit.tradeoff_summary}" if best_fit.tradeoff_summary else ".")
        )
    unpriced = [o.mode for o in options if o.fare is None]
    if unpriced:
        modes_str = ", ".join(sorted(set(unpriced)))
        sentences.append(
            f"Note: {modes_str} route(s) have live schedules/durations without published provider fares; open the official link to check ticket pricing."
        )
    return " ".join(sentences)


async def search_travel(
    req: TravelSearchRequest,
    adapter: SerpApiTravelAdapter | None = None,
) -> TravelSearchResponse:
    active_adapter = adapter or travel_adapter
    requested = set(req.modes)
    include_mixed = "mixed" in requested

    need_flight = "flight" in requested or include_mixed
    need_train = "train" in requested or include_mixed
    need_bus = "bus" in requested
    need_cab = "cab" in requested

    tasks: dict[str, asyncio.Future] = {}
    if need_flight:
        tasks["flight"] = asyncio.to_thread(active_adapter.fetch_flights, req)
    if need_train:
        tasks["train"] = asyncio.to_thread(
            active_adapter.fetch_directions, req.origin, req.destination, mode="train", currency=req.currency
        )
    if need_bus:
        tasks["bus"] = asyncio.to_thread(
            active_adapter.fetch_directions, req.origin, req.destination, mode="bus", currency=req.currency
        )
    if need_cab:
        tasks["cab"] = asyncio.to_thread(
            active_adapter.fetch_directions, req.origin, req.destination, mode="cab", currency=req.currency
        )

    keys = list(tasks.keys())
    gathered = await asyncio.gather(*tasks.values(), return_exceptions=True)
    by_mode: dict[str, list[TravelOption]] = {}
    statuses: list[ProviderStatus] = []
    for key, result in zip(keys, gathered):
        if isinstance(result, BaseException):
            logger.warning("Travel provider %s failed: %s", key, result)
            by_mode[key] = []
            if key in requested:
                statuses.append(
                    ProviderStatus(
                        provider=f"SerpApi ({key})",
                        mode=key,
                        status="error",
                        detail=redact_text_urls(f"Provider request failed: {result}"),
                    )
                )
            continue
        opts, status_obj = result
        by_mode[key] = opts
        if key in requested:
            statuses.append(status_obj)

    # Surface optional dedicated providers cleanly when unconfigured
    if not settings.google_maps_configured:
        statuses.append(
            ProviderStatus(
                provider="Google Maps Routes API",
                mode="transit/cab",
                status="missing_credentials",
                detail="Optional direct Google Routes API (including transitFare when published) is disabled.",
                required_env_vars=["GOOGLE_MAPS_API_KEY"],
            )
        )
    if not settings.amadeus_configured:
        statuses.append(
            ProviderStatus(
                provider="Amadeus Self-Service",
                mode="flight/cab",
                status="missing_credentials",
                detail="Optional Amadeus Flight & Transfer Offers provider is disabled.",
                required_env_vars=["AMADEUS_CLIENT_ID", "AMADEUS_CLIENT_SECRET"],
            )
        )

    options: list[TravelOption] = []
    for m in ("flight", "train", "bus", "cab"):
        if m in requested:
            options.extend(by_mode.get(m, []))

    now_iso = to_utc_iso()

    # Build mixed itineraries (train + cab, flight + airport cab) using real cab transfer queries
    if include_mixed:
        dest_city = _city_name(req.destination)
        mixed_created = 0
        if by_mode.get("train"):
            best_train = min(
                by_mode["train"],
                key=lambda o: o.duration_minutes if o.duration_minutes is not None else 10**9,
            )
            station_origin = f"{dest_city} Railway Station"
            try:
                cab_opts, _ = await asyncio.to_thread(
                    active_adapter.fetch_directions,
                    station_origin,
                    req.destination,
                    mode="cab",
                    currency=req.currency,
                )
            except Exception as exc:
                logger.warning("Mixed train cab lookup failed: %s", exc)
                cab_opts = []
            cab_leg = (
                cab_opts[0].legs[0]
                if cab_opts and cab_opts[0].legs
                else TravelLeg(
                    mode="cab",
                    provider="Local Transfer",
                    route=f"{station_origin} → {req.destination}",
                    retrieved_at=now_iso,
                    notes="Last-mile cab route unavailable from provider",
                )
            )
            options.append(
                _build_mixed_option(
                    option_id="mixed-train-cab",
                    primary=best_train,
                    transfer_leg=cab_leg,
                    transfer_buffer_mins=20,
                    origin=req.origin,
                    destination=req.destination,
                    currency=req.currency,
                    retrieved_at=now_iso,
                )
            )
            mixed_created += 1

        if by_mode.get("flight"):
            best_flight = min(
                by_mode["flight"],
                key=lambda o: o.fare if o.fare is not None else 10**9,
            )
            dest_iata = resolve_city_iata(req.destination)
            airport_origin = f"{dest_iata} Airport" if dest_iata else f"{dest_city} Airport"
            try:
                cab_opts, _ = await asyncio.to_thread(
                    active_adapter.fetch_directions,
                    airport_origin,
                    req.destination,
                    mode="cab",
                    currency=req.currency,
                )
            except Exception as exc:
                logger.warning("Mixed flight cab lookup failed: %s", exc)
                cab_opts = []
            cab_leg = (
                cab_opts[0].legs[0]
                if cab_opts and cab_opts[0].legs
                else TravelLeg(
                    mode="cab",
                    provider="Airport Transfer",
                    route=f"{airport_origin} → {req.destination}",
                    retrieved_at=now_iso,
                    notes="Airport cab route unavailable from provider",
                )
            )
            options.append(
                _build_mixed_option(
                    option_id="mixed-flight-cab",
                    primary=best_flight,
                    transfer_leg=cab_leg,
                    transfer_buffer_mins=30,
                    origin=req.origin,
                    destination=req.destination,
                    currency=req.currency,
                    retrieved_at=now_iso,
                )
            )
            mixed_created += 1

        statuses.append(
            ProviderStatus(
                provider="Multi-Mode Mixer",
                mode="mixed",
                status="available" if mixed_created else "no_results",
                detail=(
                    f"Built {mixed_created} mixed itinerary option(s) combining primary legs + local cab transfer."
                    if mixed_created
                    else "Insufficient primary rail/flight legs to assemble a mixed itinerary."
                ),
            )
        )

    # Budget evaluation
    for opt in options:
        if req.budget is not None and opt.fare is not None:
            opt.within_budget = opt.fare <= req.budget

    priced_complete = [o for o in options if o.fare is not None and o.fare_complete]
    priced_any = priced_complete or [o for o in options if o.fare is not None]
    cheapest = min(priced_any, key=lambda o: o.fare) if priced_any else None

    timed = [o for o in options if o.duration_minutes is not None]
    fastest = min(timed, key=lambda o: o.duration_minutes) if timed else None

    min_fare = cheapest.fare if (cheapest and cheapest.fare) else 1.0
    min_dur = float(fastest.duration_minutes) if (fastest and fastest.duration_minutes) else 1.0

    for opt in options:
        opt.score = round(_score_option(opt, req, min_fare, min_dur), 4)

    # Sort according to requested preference
    if req.preference == "cheapest":
        options.sort(key=lambda o: (o.fare is None, not o.fare_complete, o.fare or float("inf"), o.duration_minutes or 10**9))
    elif req.preference == "fastest":
        options.sort(key=lambda o: (o.duration_minutes is None, o.duration_minutes or 10**9, o.fare or float("inf")))
    else:
        options.sort(key=lambda o: o.score)

    best_fit = options[0] if options else None

    for opt in options:
        badges: list[str] = []
        if cheapest and opt.id == cheapest.id:
            badges.append("Cheapest")
        if fastest and opt.id == fastest.id:
            badges.append("Fastest")
        if best_fit and opt.id == best_fit.id:
            badges.append("Best fit")
        if opt.is_mixed:
            badges.append("Mixed itinerary")
        if opt.within_budget is True:
            badges.append("Within budget")
        elif opt.within_budget is False:
            badges.append("Over budget")
        opt.badges = badges
        opt.tradeoff_summary = _describe_option_tradeoff(opt, cheapest, fastest, req)

    recommendations = TravelRecommendations(
        cheapest_id=cheapest.id if cheapest else None,
        fastest_id=fastest.id if fastest else None,
        best_fit_id=best_fit.id if best_fit else None,
        cheapest_summary=(
            f"{cheapest.provider} · {format_money(cheapest.fare, cheapest.currency)}"
            if cheapest and cheapest.fare is not None
            else None
        ),
        fastest_summary=(
            f"{fastest.provider} · {fastest.duration_text}"
            if fastest and fastest.duration_text
            else None
        ),
        best_fit_summary=(
            f"{best_fit.provider} · {best_fit.duration_text or 'Route verified'}"
            + (f" · {format_money(best_fit.fare, best_fit.currency)}" if best_fit.fare is not None else "")
            if best_fit
            else None
        ),
    )

    tradeoff_explanation = _overall_tradeoff_explanation(options, cheapest, fastest, best_fit, req)
    query_meta = {
        "origin": req.origin,
        "destination": req.destination,
        "departure_date": req.departure_date.isoformat(),
        "return_date": req.return_date.isoformat() if req.return_date else None,
        "travelers": req.travelers,
        "budget": req.budget,
        "currency": req.currency,
        "modes": list(req.modes),
        "preference": req.preference,
    }

    lyzr_analysis: dict[str, Any] | None = None
    if req.verify_with_lyzr and settings.lyzr_configured and options:
        try:
            lyzr_analysis = await lyzr_client.verify_travel_itineraries(
                query_meta, [o.model_dump(mode="json") for o in options]
            )
            if lyzr_analysis.get("explanation"):
                tradeoff_explanation = f"{tradeoff_explanation}\n\nVerified fit: {lyzr_analysis['explanation']}"
        except Exception as exc:
            logger.warning("Lyzr travel fit verification skipped: %s", exc)
            lyzr_analysis = {"fit_verified": False, "error": str(exc)}

    band_shared = False
    if req.share_to_band and settings.band_configured and options:
        band_shared = await _share_findings_to_band(query_meta, options, tradeoff_explanation, lyzr_analysis)

    return TravelSearchResponse(
        query=query_meta,
        options=options,
        recommendations=recommendations,
        tradeoff_explanation=tradeoff_explanation,
        provider_statuses=statuses,
        lyzr_analysis=lyzr_analysis,
        band_shared=band_shared,
        retrieved_at=now_iso,
    )


async def _share_findings_to_band(
    query_meta: dict[str, Any],
    options: list[TravelOption],
    tradeoff_explanation: str,
    lyzr_analysis: dict[str, Any] | None,
) -> bool:
    room_id = get_band_room_id()
    scout = get_scout_client()
    verifier = get_verifier_client()
    if not room_id or not scout.configured:
        return False
    try:
        top_lines = "\n".join(
            f"• {o.mode.upper()} ({o.provider}): {o.route} — "
            f"{format_money(o.fare, o.currency) if o.fare is not None else 'Fare unavailable'}, "
            f"{o.duration_text or 'Duration N/A'}"
            for o in options[:3]
        )
        text = (
            f"🧭 **Divya Drishti Travel Planner — {query_meta['origin']} → {query_meta['destination']}**\n"
            f"Date: {query_meta['departure_date']} · Travelers: {query_meta['travelers']}\n\n"
            f"{top_lines}\n\n"
            f"**Tradeoffs:** {tradeoff_explanation}"
        )
        await scout.send_travel_findings(
            room_id,
            text,
            {"query": query_meta, "option_count": len(options)},
        )
        if verifier.configured and lyzr_analysis and lyzr_analysis.get("best_fit_option_id"):
            await verifier.send_travel_findings(
                room_id,
                f"✅ **Travel Verifier Fit:** Option `{lyzr_analysis['best_fit_option_id']}` — {lyzr_analysis.get('explanation', '')}",
                {"lyzr_analysis": lyzr_analysis},
            )
        return True
    except Exception as exc:
        logger.warning("BAND travel handoff failed: %s", exc)
        return False


async def share_travel_to_room(
    db: Session,
    room: Room,
    user: User,
    payload: TravelShareRequest,
) -> MessageOut:
    opt = payload.option
    fare_str = format_money(opt.fare, opt.currency) if opt.fare is not None else "Check operator link"
    reply = (
        f"{user.name} shared a {opt.mode} option: {opt.route} ({opt.provider}) — "
        f"{fare_str}{f' · {opt.duration_text}' if opt.duration_text else ''}."
    )
    if payload.note:
        reply = f"{reply}\nNote: {payload.note.strip()}"

    results_item = {
        "title": f"{opt.mode.upper()} · {opt.provider} ({opt.route})",
        "url": opt.booking_url,
        "source": opt.provider,
        "snippet": opt.tradeoff_summary,
        "price": opt.fare,
        "currency": opt.currency,
        "action_label": "Open official booking link" if opt.booking_url else None,
    }
    stored = {
        "action": "travel_option",
        "kind": "research",
        "reply": reply,
        "summary": reply,
        "results": [results_item] if opt.booking_url or opt.tradeoff_summary else [],
        "sources": ([{"title": opt.provider, "url": opt.booking_url}] if opt.booking_url else []),
        "travel_option": opt.model_dump(mode="json"),
    }
    bot_msg = Message(
        room_id=room.id,
        sender_id=None,
        message_text=json.dumps(stored, ensure_ascii=False),
        message_type="bot",
    )
    db.add(bot_msg)
    db.commit()
    db.refresh(bot_msg)

    msg_out = MessageOut.model_validate(bot_msg)
    ws_manager.broadcast_room_sync(
        room.id,
        {"type": "message", "message": msg_out.model_dump(mode="json")},
    )

    if payload.share_to_band and settings.band_configured:
        await _share_findings_to_band(
            {
                "origin": opt.route.split("→")[0].strip() if "→" in opt.route else opt.route,
                "destination": opt.route.split("→")[-1].strip() if "→" in opt.route else opt.route,
                "departure_date": opt.departure_time or opt.retrieved_at,
                "travelers": 1,
            },
            [opt],
            opt.tradeoff_summary,
            None,
        )

    return msg_out
