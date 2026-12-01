"""Lyzr Studio Agent client for structured verification of watch triggers and travel fit.

Docs:
- https://docs.lyzr.ai/enterprise/get-started/concepts/agents
- Studio v3 Inference endpoint: POST https://agent-prod.studio.lyzr.ai/v3/inference/chat/

The Lyzr Verifier agent does NOT fetch external prices or notices; it analyzes
only the observation and source URLs already collected by Divya Drishti's providers
and returns a structured JSON verdict (`verified`, `no_change`, or `needs_review`).
"""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

DEFAULT_LYZR_ENDPOINT = "https://agent-prod.studio.lyzr.ai/v3/inference/chat/"
_STATUS_MAP = {
    "verified": "verified",
    "confirmed": "verified",
    "no_change": "no_change",
    "unchanged": "no_change",
    "needs_review": "needs_review",
    "uncertain": "needs_review",
    "ambiguous": "needs_review",
    "unknown": "needs_review",
    "flagged": "needs_review",
}


def resolve_lyzr_inference_url(configured_url: str | None) -> str:
    """Resolve the Studio v3 inference URL even if LYZR_AGENT_URL holds a Studio UI link."""

    raw = (configured_url or "").strip().rstrip("/")
    if not raw or "studio.lyzr.ai/create-new-agent" in raw or raw in {"https://studio.lyzr.ai", "https://api.lyzr.ai"}:
        return DEFAULT_LYZR_ENDPOINT
    if raw.endswith("/v3/inference/chat") or raw.endswith("/v3/chat"):
        return f"{raw}/" if raw.endswith("/v3/inference/chat") else raw
    return f"{raw}/v3/inference/chat/"


def _extract_json_content(raw_content: str) -> dict[str, Any]:
    text = (raw_content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE | re.DOTALL).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise ValueError("Lyzr returned non-JSON content")
        data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise ValueError("Lyzr response JSON must be an object")
    return data


@dataclass
class LyzrVerificationResult:
    """Structured result from the Lyzr Verifier agent."""

    status: str  # "verified" | "no_change" | "needs_review"
    explanation: str
    source_evidence: list[dict[str, str]]  # each: {"url": "...", "title": "..."}
    confidence: float  # 0.0 - 1.0
    raw_response: dict | None = None
    latency_ms: int | None = None


class LyzrClient:
    """Client for invoking a Lyzr Studio agent with structured JSON output."""

    BASE_URL = DEFAULT_LYZR_ENDPOINT

    VERIFICATION_SCHEMA = {
        "type": "object",
        "properties": {
            "status": {
                "type": "string",
                "enum": ["verified", "no_change", "needs_review"],
            },
            "explanation": {"type": "string"},
            "source_evidence": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "format": "uri"},
                        "title": {"type": "string"},
                    },
                    "required": ["url", "title"],
                },
            },
            "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        },
        "required": ["status", "explanation", "source_evidence", "confidence"],
        "additionalProperties": False,
    }

    def __init__(
        self,
        api_key: str | None = None,
        agent_id: str | None = None,
        base_url: str | None = None,
        timeout: int = 60,
    ) -> None:
        self._api_key = api_key
        self._agent_id = agent_id
        self._base_url = base_url
        self.timeout = timeout
        self._client: httpx.AsyncClient | None = None

    @property
    def api_key(self) -> str:
        return self._api_key or getattr(settings, "lyzr_api_key", "") or ""

    @property
    def agent_id(self) -> str:
        return self._agent_id or getattr(settings, "lyzr_agent_id", "") or ""

    @property
    def inference_url(self) -> str:
        return resolve_lyzr_inference_url(
            self._base_url if self._base_url is not None else getattr(settings, "lyzr_agent_url", None)
        )

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.agent_id)

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                headers={
                    "x-api-key": self.api_key,
                    "Content-Type": "application/json",
                },
                timeout=self.timeout,
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    def _build_verification_prompt(
        self,
        watch_type: str,
        rule: dict[str, Any],
        observation: dict[str, Any],
        sources: list[dict[str, Any]],
        correlation_id: str,
    ) -> str:
        obs_summary = self._summarize_observation(watch_type, rule, observation)
        source_list = "\n".join(
            f"{i+1}. {s.get('title', 'Untitled')} - {s.get('url', 'No URL')}"
            for i, s in enumerate(sources)
        ) or "No sources supplied."

        return f"""Correlation ID: {correlation_id}

You are the Divya Drishti Verifier agent. Analyze this watch observation and determine if it represents a genuine, verified change backed by the provided sources.

WATCH TYPE: {watch_type}
WATCH RULE: {json.dumps(rule, indent=2)}

OBSERVATION SUMMARY:
{obs_summary}

FULL OBSERVATION DATA:
{json.dumps(observation, indent=2)}

AVAILABLE SOURCES:
{source_list}

INSTRUCTIONS:
1. Analyze ONLY the supplied observation and sources. Do NOT invent prices, URLs, or facts.
2. Output ONLY raw JSON matching the exact schema below (no markdown fences).
3. Use status "verified" only when the observation crosses the rule threshold AND you cite at least one source from AVAILABLE SOURCES in source_evidence.
4. Use status "no_change" if no meaningful threshold change occurred.
5. Use status "needs_review" if evidence is missing, stale, or uncertain.

JSON OUTPUT SCHEMA:
{{
  "status": "verified" | "no_change" | "needs_review",
  "explanation": "Concise human explanation citing the supplied source(s)",
  "source_evidence": [{{"url": "...", "title": "..."}}],
  "confidence": 0.0
}}"""

    def _summarize_observation(
        self, watch_type: str, rule: dict[str, Any], observation: dict[str, Any]
    ) -> str:
        if watch_type == "flight":
            return (
                f"Flight {rule.get('origin')} → {rule.get('destination')} on {rule.get('travel_date')}: "
                f"lowest fare {observation.get('current_price')} {rule.get('currency', 'INR')} "
                f"(target {rule.get('condition', 'below')} {rule.get('target_price')} {rule.get('currency', 'INR')})"
            )
        if watch_type == "stock":
            symbol = rule.get("symbol")
            condition = rule.get("condition")
            if condition == "absolute_change_greater_than":
                return (
                    f"{symbol} moved {observation.get('percent_change', 0):+.2f}% "
                    f"(threshold {rule.get('threshold_percent')}% {rule.get('direction', 'either')}), "
                    f"now {observation.get('current_price')} {observation.get('currency', 'INR')}"
                )
            return (
                f"{symbol} at {observation.get('current_price')} {observation.get('currency', 'INR')} "
                f"(target {condition} {rule.get('target_price')} {observation.get('currency', 'INR')})"
            )
        if watch_type == "job_notification":
            notices = observation.get("notices") or []
            return f"{len(notices)} official notice(s) found for keywords: {rule.get('keywords')}"
        if watch_type == "topic":
            mode = rule.get("mode", "new_results")
            if mode in {"price_below", "price_above"}:
                return (
                    f"Price for '{rule.get('query')}': {observation.get('current_price')} "
                    f"{rule.get('currency', 'INR')} (target {mode.split('_')[1]} "
                    f"{rule.get('target_price')} {rule.get('currency', 'INR')})"
                )
            items = observation.get("items") or []
            return f"{len(items)} new result(s) found for '{rule.get('query')}' on {rule.get('source')}"
        return f"{watch_type} observation: {json.dumps(observation)}"

    async def _invoke_studio(self, message: str, session_id: str) -> tuple[dict[str, Any], dict[str, Any], int]:
        client = await self._get_client()
        payload = {
            "user_id": "divyadrishti-verifier",
            "agent_id": self.agent_id,
            "session_id": session_id,
            "message": message,
        }
        started = time.perf_counter()
        response = await client.post(
            self.inference_url,
            headers={"x-api-key": self.api_key, "Content-Type": "application/json"},
            json=payload,
        )
        response.raise_for_status()
        latency_ms = int((time.perf_counter() - started) * 1000)
        data = response.json()

        content: str | None = None
        if isinstance(data.get("response"), str):
            content = data["response"]
        elif data.get("choices"):
            content = data["choices"][0].get("message", {}).get("content")
        elif isinstance(data.get("content"), str):
            content = data["content"]

        if not content:
            raise ValueError("Lyzr response missing content")

        parsed = _extract_json_content(content)
        return parsed, data, latency_ms

    async def verify_observation(
        self,
        watch_type: str,
        rule: dict[str, Any],
        observation: dict[str, Any],
        sources: list[dict[str, Any]],
        correlation_id: str | None = None,
    ) -> LyzrVerificationResult:
        """Invoke the Lyzr Verifier agent to analyze the observation."""

        if not self.configured:
            raise RuntimeError("Lyzr client not configured (missing LYZR_API_KEY or LYZR_AGENT_ID)")

        correlation_id = correlation_id or str(uuid.uuid4())
        prompt = self._build_verification_prompt(watch_type, rule, observation, sources, correlation_id)

        try:
            logger.info("Invoking Lyzr Verifier agent for correlation_id=%s", correlation_id)
            result_data, data, latency_ms = await self._invoke_studio(prompt, correlation_id)

            raw_status = str(result_data.get("status") or "").strip().lower()
            normalized_status = _STATUS_MAP.get(raw_status)
            if normalized_status is None:
                raise ValueError(f"Invalid Lyzr status: {result_data.get('status')}")

            explanation = str(result_data.get("explanation") or "").strip()
            if not explanation:
                raise ValueError("Lyzr response missing explanation")

            raw_evidence = result_data.get("source_evidence") or []
            if not isinstance(raw_evidence, list):
                raw_evidence = []

            # Keep only evidence dictionaries that appear in supplied sources when supplied.
            provided_urls = {s.get("url") for s in sources if isinstance(s, dict) and s.get("url")}
            clean_evidence: list[dict[str, str]] = []
            for item in raw_evidence:
                if not isinstance(item, dict) or not item.get("url"):
                    continue
                url = str(item["url"])
                if provided_urls and url not in provided_urls:
                    logger.warning("Dropping non-supplied Lyzr source URL (%s) for correlation_id=%s", url, correlation_id)
                    continue
                clean_evidence.append({"url": url, "title": str(item.get("title") or url)})

            confidence = max(0.0, min(1.0, float(result_data.get("confidence", 0.5))))
            return LyzrVerificationResult(
                status=normalized_status,
                explanation=explanation,
                source_evidence=clean_evidence,
                confidence=confidence,
                raw_response=data,
                latency_ms=latency_ms,
            )
        except httpx.HTTPError as exc:
            logger.error("Lyzr API request failed for correlation_id=%s: %s", correlation_id, exc)
            raise RuntimeError(f"Lyzr API request failed: {exc}") from exc

    async def verify_travel_itineraries(
        self,
        query: dict[str, Any],
        options: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Use Lyzr structured output to verify itinerary fit strictly from grounded provider options."""

        if not self.configured:
            raise RuntimeError("Lyzr client not configured")
        if not options:
            return {
                "best_fit_option_id": None,
                "fit_verified": False,
                "explanation": "No provider options available to verify.",
                "warnings": [],
            }

        valid_ids = {str(o["id"]) for o in options}
        grounded = [
            {
                "id": o["id"],
                "mode": o["mode"],
                "provider": o["provider"],
                "route": o["route"],
                "duration_minutes": o.get("duration_minutes"),
                "stops_or_transfers": o.get("stops_or_transfers"),
                "fare": o.get("fare"),
                "cab_fare": o.get("cab_fare"),
                "fare_complete": o.get("fare_complete"),
                "currency": o.get("currency"),
                "within_budget": o.get("within_budget"),
            }
            for o in options
        ]
        prompt = (
            "Evaluate which grounded travel option best fits the traveler's query (transfer buffer, dates, budget fit). "
            "Do NOT invent or modify any fares, times, or routes. Return ONLY JSON: "
            '{"best_fit_option_id":"...","fit_verified":true,"explanation":"...","warnings":["..."]}\n\n'
            f"QUERY: {json.dumps(query)}\n"
            f"OPTIONS: {json.dumps(grounded)}\n"
        )
        parsed, _raw, latency_ms = await self._invoke_studio(prompt, f"travel-{uuid.uuid4()}")
        best_id = str(parsed.get("best_fit_option_id") or "")
        if best_id not in valid_ids:
            raise ValueError(f"Lyzr returned unknown option id: {best_id}")
        return {
            "best_fit_option_id": best_id,
            "fit_verified": bool(parsed.get("fit_verified")),
            "explanation": str(parsed.get("explanation") or "").strip(),
            "warnings": [str(w) for w in (parsed.get("warnings") or []) if str(w).strip()],
            "latency_ms": latency_ms,
        }


lyzr_client = LyzrClient()
