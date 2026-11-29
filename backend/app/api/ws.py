"""Native FastAPI WebSocket endpoints for room chat and user alert notifications."""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect, status

from app.core.database import SessionLocal
from app.core.security import decode_access_token
from app.integrations.serpapi_client import ProviderError
from app.models.room import Room
from app.models.user import User
from app.services import room_service
from app.services.ws_manager import ws_manager

logger = logging.getLogger(__name__)

router = APIRouter(tags=["websockets"])


def _extract_token(websocket: WebSocket) -> str | None:
    token = websocket.query_params.get("token")
    if token:
        return token.strip()
    auth_header = websocket.headers.get("authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return None


def _authenticate_user(token: str | None) -> int | None:
    if not token:
        return None
    user_id = decode_access_token(token)
    if user_id is None:
        return None
    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        return user.id if user is not None else None
    finally:
        db.close()


def _authenticate_room_member(token: str | None, room_id: int) -> int | None:
    if not token:
        return None
    user_id = decode_access_token(token)
    if user_id is None:
        return None
    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        room = db.get(Room, room_id)
        if user is None or room is None:
            return None
        if room_service.get_membership(db, room.id, user.id) is None:
            return None
        return user.id
    finally:
        db.close()


def _send_room_message_sync(room_id: int, user_id: int, message_text: str) -> None:
    from app.api.messages import create_room_message

    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=401, detail="User not found")
        room = room_service.get_room_for_user(db, room_id, user)
        create_room_message(db, room, user, message_text)
    finally:
        db.close()


@router.websocket("/ws/rooms/{room_id}")
async def room_websocket(websocket: WebSocket, room_id: int) -> None:
    token = _extract_token(websocket)
    user_id = _authenticate_room_member(token, room_id)
    if user_id is None:
        await websocket.close(
            code=status.WS_1008_POLICY_VIOLATION,
            reason="Not authenticated or not a member of this room",
        )
        return

    await ws_manager.connect_room(room_id, user_id, websocket)
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                payload = json.loads(raw)
            except ValueError:
                await websocket.send_json({"type": "error", "detail": "Invalid JSON message"})
                continue

            if not isinstance(payload, dict):
                await websocket.send_json({"type": "error", "detail": "Invalid message payload"})
                continue

            msg_type = payload.get("type")
            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue

            if msg_type == "message" or "message_text" in payload:
                text = str(payload.get("message_text", "")).strip()
                if not text or len(text) > 4000:
                    await websocket.send_json(
                        {"type": "error", "detail": "message_text must be 1-4000 characters"}
                    )
                    continue
                try:
                    await asyncio.to_thread(_send_room_message_sync, room_id, user_id, text)
                except HTTPException as exc:
                    await websocket.send_json({"type": "error", "detail": exc.detail})
                except ProviderError as exc:
                    await websocket.send_json({"type": "error", "detail": exc.message})
                except Exception:
                    logger.exception("WebSocket message handling failed in room %s", room_id)
                    await websocket.send_json({"type": "error", "detail": "Message failed"})
    except WebSocketDisconnect:
        pass
    finally:
        await ws_manager.disconnect_room(room_id, websocket)


@router.websocket("/ws/notifications")
async def notifications_websocket(websocket: WebSocket) -> None:
    token = _extract_token(websocket)
    user_id = _authenticate_user(token)
    if user_id is None:
        await websocket.close(
            code=status.WS_1008_POLICY_VIOLATION,
            reason="Not authenticated",
        )
        return

    await ws_manager.connect_notifications(user_id, websocket)
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                payload = json.loads(raw)
            except ValueError:
                continue
            if isinstance(payload, dict) and payload.get("type") == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        await ws_manager.disconnect_notifications(user_id, websocket)
