"""BAND collaboration client for Scout-to-Verifier agent handoff.

Docs:
- https://docs.band.ai/quickstart
- https://docs.band.ai/connect/choose-integration-path

BAND agents use the Agent REST API (`https://app.band.ai/api/v1/agent`) with
`X-API-Key` authentication and mention-scoped room routing (`@handle`), plus an
optional WebSocket worker (`band_listener.py`) for receiving live mentions.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


def normalize_band_agent_base_url(configured_host: str | None) -> str:
    """Resolve BAND's Agent REST API base URL without breaking legacy host settings."""

    host = (configured_host or "").strip().rstrip("/")
    if not host or host in {"https://api.band.ai", "https://app.band.ai"}:
        return "https://app.band.ai/api/v1/agent"
    if host.endswith("/api/v1/agent"):
        return host
    return f"{host}/api/v1/agent" if "/api/" not in host else host


def band_room_url(room_id: str | None) -> str | None:
    if not room_id:
        return None
    return f"https://app.band.ai/chats/{room_id}"


@dataclass
class BandMessage:
    """A message to send to a BAND room."""

    room_id: str
    text: str
    message_type: str = "text"
    mentions: list[str] | None = None
    metadata: dict[str, Any] | None = None


@dataclass
class BandAgentConfig:
    """Configuration for a BAND agent identity."""

    agent_id: str
    api_key: str
    name: str


class BandClient:
    """Client for sending messages and events to BAND rooms via the Agent REST API."""

    BASE_URL = "https://app.band.ai/api/v1/agent"
    SEND_MESSAGE_ENDPOINT = "/chats/{room_id}/messages"
    SEND_EVENT_ENDPOINT = "/chats/{room_id}/events"
    PARTICIPANTS_ENDPOINT = "/chats/{room_id}/participants"

    def __init__(
        self,
        agent_config: BandAgentConfig,
        base_url: str | None = None,
        timeout: int = 30,
    ) -> None:
        self.agent_config = agent_config
        configured_host = base_url if base_url is not None else getattr(settings, "band_api_host", None)
        self.base_url = normalize_band_agent_base_url(configured_host)
        self.timeout = timeout
        self._client: httpx.AsyncClient | None = None
        self._participants_cache: dict[str, list[dict[str, Any]]] = {}

    @property
    def configured(self) -> bool:
        return bool(self.agent_config.agent_id and self.agent_config.api_key)

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url.rstrip("/"),
                headers={
                    "X-API-Key": self.agent_config.api_key,
                    "Content-Type": "application/json",
                },
                timeout=self.timeout,
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def get_participants(self, room_id: str) -> list[dict[str, Any]]:
        """Fetch room participants so mention handles stay grounded in the live BAND room."""

        if room_id in self._participants_cache:
            return self._participants_cache[room_id]
        if not self.configured:
            return []
        client = await self._get_client()
        try:
            response = await client.get(self.PARTICIPANTS_ENDPOINT.format(room_id=room_id))
            response.raise_for_status()
            rows = response.json().get("data") or []
            if isinstance(rows, list):
                self._participants_cache[room_id] = rows
                return rows
        except httpx.HTTPError as exc:
            logger.warning("Failed to load BAND participants for room %s: %s", room_id, exc)
        return []

    async def _resolve_target_handles(
        self,
        room_id: str,
        *,
        prefer_agent_id: str | None = None,
        prefer_human: bool = False,
    ) -> list[str]:
        participants = await self.get_participants(room_id)
        if not participants:
            return []

        if prefer_agent_id:
            for p in participants:
                if p.get("id") == prefer_agent_id and p.get("handle"):
                    return [str(p["handle"])]

        if prefer_human:
            humans = [str(p["handle"]) for p in participants if p.get("type") == "User" and p.get("handle")]
            if humans:
                return humans[:1]

        others = [
            str(p["handle"])
            for p in participants
            if p.get("id") != self.agent_config.agent_id and p.get("handle")
        ]
        if others:
            return others[:1]

        first = next((str(p["handle"]) for p in participants if p.get("handle")), None)
        return [first] if first else []

    async def send_message(self, message: BandMessage) -> dict[str, Any]:
        """Send a mention-routed message to a BAND room via POST /chats/{room_id}/messages."""

        if not self.configured:
            raise RuntimeError(f"BAND agent {self.agent_config.name} not configured")

        client = await self._get_client()
        url = self.SEND_MESSAGE_ENDPOINT.format(room_id=message.room_id)
        mentions = list(message.mentions or [])
        if not mentions:
            mentions = await self._resolve_target_handles(message.room_id)
        if not mentions:
            raise RuntimeError(f"BAND room {message.room_id} has no mentionable participants")

        content = message.text.strip()
        if not any(f"@{handle}" in content for handle in mentions):
            prefix = " ".join(f"@{handle}" for handle in mentions)
            content = f"{prefix} {content}"

        payload = {
            "message": {
                "content": content[:16000],
                "mentions": [{"handle": handle} for handle in mentions],
            }
        }

        started = time.perf_counter()
        try:
            logger.info(
                "Sending BAND message from %s to room %s (mentions=%s)",
                self.agent_config.name,
                message.room_id,
                mentions,
            )
            response = await client.post(url, json=payload)
            response.raise_for_status()
            data = response.json()
            inner = data.get("data") if isinstance(data.get("data"), dict) else data
            return {
                "message_id": inner.get("id") if isinstance(inner, dict) else None,
                "success": True,
                "recipients": inner.get("recipients", []) if isinstance(inner, dict) else [],
                "mentions": mentions,
                "room_url": band_room_url(message.room_id),
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "raw": data,
            }
        except httpx.HTTPError as exc:
            detail = exc.response.text[:300] if isinstance(exc, httpx.HTTPStatusError) else str(exc)
            logger.error(
                "BAND send_message failed for agent %s: %s (%s)",
                self.agent_config.name,
                exc,
                detail,
            )
            raise RuntimeError(f"BAND send failed: {exc}") from exc

    async def send_event(
        self,
        room_id: str,
        content: str,
        message_type: str = "tool_result",
    ) -> dict[str, Any]:
        """Post a non-routed structured agent event via POST /chats/{room_id}/events."""

        if not self.configured:
            raise RuntimeError(f"BAND agent {self.agent_config.name} not configured")
        client = await self._get_client()
        url = self.SEND_EVENT_ENDPOINT.format(room_id=room_id)
        payload = {"event": {"content": content[:16000], "message_type": message_type}}
        response = await client.post(url, json=payload)
        response.raise_for_status()
        return response.json()

    async def send_scout_candidate(
        self,
        room_id: str,
        watch_type: str,
        rule: dict[str, Any],
        observation: dict[str, Any],
        sources: list[dict[str, Any]],
        correlation_id: str,
    ) -> dict[str, Any]:
        """Post a candidate change from Scout mentioning the Verifier agent in BAND."""

        summary = self._format_scout_summary(watch_type, rule, observation)
        verifier_handles = await self._resolve_target_handles(
            room_id,
            prefer_agent_id=getattr(settings, "band_verifier_agent_id", None),
        )
        mention_tag = f"@{verifier_handles[0]} " if verifier_handles else ""

        sources_text = "\n".join(
            f"  • {s.get('title', 'Source')} — {s.get('url', 'No URL')}"
            for s in sources[:5]
        ) or "  • No external sources collected yet"

        text = (
            f"{mention_tag}🔍 **Divya Drishti Scout — Candidate Change**\n"
            f"Correlation ID: `{correlation_id}`\n\n"
            f"**Watch Type:** {watch_type}\n"
            f"**Summary:** {summary}\n\n"
            f"**Sources:**\n{sources_text}\n\n"
            f"⏳ Handing off to Verifier + Lyzr for structured evidence verification."
        )

        message = BandMessage(
            room_id=room_id,
            text=text,
            message_type="card",
            mentions=verifier_handles,
            metadata={
                "nazar_type": "scout_candidate",
                "correlation_id": correlation_id,
                "watch_type": watch_type,
                "rule": rule,
                "observation": observation,
                "sources": sources,
                "timestamp": datetime.utcnow().isoformat() + "Z",
            },
        )
        return await self.send_message(message)

    async def send_verifier_result(
        self,
        room_id: str,
        correlation_id: str,
        verification_result: Any,
        final_decision: str,
    ) -> dict[str, Any]:
        """Post the Verifier agent's Lyzr-backed verdict to the BAND room."""

        status_emoji = {
            "verified": "✅",
            "no_change": "➖",
            "needs_review": "⚠️",
        }.get(verification_result.status, "❓")

        decision_text = {
            "alert_sent": "Alert created and delivered to family room",
            "no_alert": "No alert — no verified change",
            "needs_human_review": "Held for human review (no automatic alert sent)",
        }.get(final_decision, final_decision)

        owner_handles = await self._resolve_target_handles(room_id, prefer_human=True)
        mention_tag = f"@{owner_handles[0]} " if owner_handles else ""

        evidence_text = "\n".join(
            f"  • {e.get('title', 'Evidence')} — {e.get('url', 'No URL')}"
            for e in (verification_result.source_evidence or [])
        ) or "  • None cited"

        latency = getattr(verification_result, "latency_ms", None)
        latency_line = f"\n**Lyzr Latency:** {latency} ms" if latency is not None else ""

        text = (
            f"{mention_tag}{status_emoji} **Divya Drishti Verifier — Analysis Complete**\n"
            f"Correlation ID: `{correlation_id}`\n\n"
            f"**Status:** {verification_result.status.upper()}\n"
            f"**Confidence:** {verification_result.confidence:.0%}{latency_line}\n"
            f"**Explanation:** {verification_result.explanation}\n\n"
            f"**Cited Evidence:**\n{evidence_text}\n\n"
            f"**Decision:** {decision_text}"
        )

        message = BandMessage(
            room_id=room_id,
            text=text,
            message_type="card",
            mentions=owner_handles,
            metadata={
                "nazar_type": "verifier_result",
                "correlation_id": correlation_id,
                "verification_status": verification_result.status,
                "confidence": verification_result.confidence,
                "explanation": verification_result.explanation,
                "source_evidence": verification_result.source_evidence,
                "final_decision": final_decision,
                "timestamp": datetime.utcnow().isoformat() + "Z",
            },
        )
        return await self.send_message(message)

    async def send_disagreement_notice(
        self,
        room_id: str,
        correlation_id: str,
        scout_observation: dict[str, Any],
        verifier_result: Any,
        reason: str,
    ) -> dict[str, Any]:
        """Post a notice when agents disagree or source evidence is missing."""

        owner_handles = await self._resolve_target_handles(room_id, prefer_human=True)
        mention_tag = f"@{owner_handles[0]} " if owner_handles else ""

        text = (
            f"{mention_tag}⚠️ **Divya Drishti — Safety Rule Triggered (Needs Review)**\n"
            f"Correlation ID: `{correlation_id}`\n\n"
            f"**Reason:** {reason}\n\n"
            f"**Scout Observation:** {json.dumps(scout_observation, indent=2)[:400]}\n"
            f"**Verifier Result:** {verifier_result.status} ({verifier_result.confidence:.0%})\n\n"
            f"👥 **Human review required.** Safety policy downgraded this verdict; no automatic alert was sent."
        )

        message = BandMessage(
            room_id=room_id,
            text=text,
            message_type="card",
            mentions=owner_handles,
            metadata={
                "nazar_type": "disagreement",
                "correlation_id": correlation_id,
                "reason": reason,
                "scout_observation": scout_observation,
                "verifier_result": {
                    "status": verifier_result.status,
                    "confidence": verifier_result.confidence,
                },
                "timestamp": datetime.utcnow().isoformat() + "Z",
            },
        )
        return await self.send_message(message)

    async def send_travel_findings(
        self,
        room_id: str,
        summary_text: str,
        metadata: dict[str, Any],
    ) -> dict[str, Any]:
        """Share grounded multi-mode travel findings with the BAND group."""

        mentions = await self._resolve_target_handles(room_id, prefer_human=True)
        message = BandMessage(
            room_id=room_id,
            text=summary_text,
            message_type="card",
            mentions=mentions,
            metadata={
                "nazar_type": "travel_findings",
                **metadata,
                "timestamp": datetime.utcnow().isoformat() + "Z",
            },
        )
        return await self.send_message(message)

    def _format_scout_summary(self, watch_type: str, rule: dict[str, Any], observation: dict[str, Any]) -> str:
        """Format a human-readable summary for the Scout message."""
        if watch_type == "flight":
            return (
                f"Flight {rule.get('origin')} → {rule.get('destination')} on {rule.get('travel_date')}: "
                f"fare {observation.get('current_price')} {rule.get('currency', 'INR')} "
                f"(target {rule.get('condition', 'below')} {rule.get('target_price')})"
            )
        if watch_type == "stock":
            symbol = rule.get("symbol")
            condition = rule.get("condition")
            if condition == "absolute_change_greater_than":
                return (
                    f"{symbol} moved {observation.get('percent_change', 0):+.2f}% "
                    f"(threshold {rule.get('threshold_percent')}%)"
                )
            return f"{symbol} at {observation.get('current_price')} {observation.get('currency', 'INR')}"
        if watch_type == "job_notification":
            notices = observation.get("notices") or []
            return f"{len(notices)} official notice(s) for '{', '.join(rule.get('keywords', []))}'"
        if watch_type == "topic":
            mode = rule.get("mode", "new_results")
            if mode in {"price_below", "price_above"}:
                return f"Price for '{rule.get('query')}': {observation.get('current_price')} {rule.get('currency', 'INR')}"
            items = observation.get("items") or []
            return f"{len(items)} new result(s) for '{rule.get('query')}'"
        return f"{watch_type}: {json.dumps(observation)[:200]}"


# --- WebSocket Listener for Live Mentions ---

class BandWebSocketListener:
    """WebSocket listener for receiving live BAND room messages and mentions."""

    def __init__(
        self,
        agent_config: BandAgentConfig,
        room_id: str,
        on_message_callback: Any,
        base_url: str | None = None,
    ) -> None:
        self.agent_config = agent_config
        self.room_id = room_id
        self.on_message_callback = on_message_callback
        self.base_url = (base_url or getattr(settings, "band_ws_host", None) or "wss://app.band.ai").rstrip("/")
        self._ws: Any = None
        self._running = False

    async def connect(self) -> None:
        import websockets

        ws_url = f"{self.base_url}/v1/ws?agent_id={self.agent_config.agent_id}&api_key={self.agent_config.api_key}&room_id={self.room_id}"
        logger.info("Connecting BAND WebSocket for agent %s to room %s", self.agent_config.name, self.room_id)
        self._ws = await websockets.connect(ws_url)
        self._running = True

    async def listen(self) -> None:
        if not self._ws:
            await self.connect()

        try:
            async for message in self._ws:
                if not self._running:
                    break
                try:
                    data = json.loads(message)
                    await self.on_message_callback(data)
                except json.JSONDecodeError:
                    logger.warning("Received non-JSON WebSocket message: %s", str(message)[:200])
                except Exception:
                    logger.exception("Error handling BAND WebSocket message")
        except Exception as exc:
            logger.error("BAND WebSocket connection error: %s", exc)
            self._running = False
            raise

    async def close(self) -> None:
        self._running = False
        if self._ws:
            await self._ws.close()
            self._ws = None


def get_scout_agent() -> BandAgentConfig:
    return BandAgentConfig(
        agent_id=getattr(settings, "band_scout_agent_id", ""),
        api_key=getattr(settings, "band_scout_api_key", ""),
        name="Divya Drishti Scout",
    )


def get_verifier_agent() -> BandAgentConfig:
    return BandAgentConfig(
        agent_id=getattr(settings, "band_verifier_agent_id", ""),
        api_key=getattr(settings, "band_verifier_api_key", ""),
        name="Divya Drishti Verifier",
    )


def get_band_room_id() -> str:
    return getattr(settings, "band_room_id", "")


_scout_client: BandClient | None = None
_verifier_client: BandClient | None = None


def get_scout_client() -> BandClient:
    global _scout_client
    if _scout_client is None:
        _scout_client = BandClient(get_scout_agent())
    return _scout_client


def get_verifier_client() -> BandClient:
    global _verifier_client
    if _verifier_client is None:
        _verifier_client = BandClient(get_verifier_agent())
    return _verifier_client


async def close_band_clients() -> None:
    global _scout_client, _verifier_client
    if _scout_client:
        await _scout_client.close()
        _scout_client = None
    if _verifier_client:
        await _verifier_client.close()
        _verifier_client = None
