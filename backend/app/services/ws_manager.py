"""In-memory FastAPI WebSocket connection manager for rooms and user notifications."""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Iterable
from threading import Lock
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Tracks active WebSocket clients per room and per user, with thread-safe broadcast helpers."""

    def __init__(self) -> None:
        self._rooms: dict[int, dict[WebSocket, int]] = defaultdict(dict)
        self._notifications: dict[int, set[WebSocket]] = defaultdict(set)
        self._lock = Lock()
        self._loop: asyncio.AbstractEventLoop | None = None

    def set_loop(self, loop: asyncio.AbstractEventLoop | None) -> None:
        with self._lock:
            self._loop = loop

    def online_user_ids(self, room_id: int) -> list[int]:
        with self._lock:
            return sorted(set(self._rooms.get(room_id, {}).values()))

    async def connect_room(self, room_id: int, user_id: int, websocket: WebSocket) -> None:
        await websocket.accept()
        with self._lock:
            self._rooms[room_id][websocket] = user_id
            online = sorted(set(self._rooms[room_id].values()))

        await websocket.send_json(
            {"type": "connected", "room_id": room_id, "online_user_ids": online}
        )
        await self.broadcast_room(
            room_id,
            {"type": "presence", "room_id": room_id, "online_user_ids": online},
            exclude=websocket,
        )

    async def disconnect_room(self, room_id: int, websocket: WebSocket) -> None:
        online: list[int] | None = None
        with self._lock:
            room_sockets = self._rooms.get(room_id)
            if room_sockets and websocket in room_sockets:
                room_sockets.pop(websocket, None)
                if not room_sockets:
                    self._rooms.pop(room_id, None)
                else:
                    online = sorted(set(room_sockets.values()))

        if online is not None:
            await self.broadcast_room(
                room_id,
                {"type": "presence", "room_id": room_id, "online_user_ids": online},
            )

    async def broadcast_room(
        self,
        room_id: int,
        event: dict[str, Any],
        *,
        exclude: WebSocket | None = None,
    ) -> None:
        with self._lock:
            sockets = [
                ws for ws in self._rooms.get(room_id, {}).keys() if ws is not exclude
            ]

        if not sockets:
            return

        stale: list[WebSocket] = []
        for ws in sockets:
            try:
                await ws.send_json(event)
            except Exception:
                stale.append(ws)

        if stale:
            for ws in stale:
                await self.disconnect_room(room_id, ws)

    def broadcast_room_sync(self, room_id: int, event: dict[str, Any]) -> None:
        """Schedule a room broadcast safely from sync routes or background worker threads."""

        with self._lock:
            loop = self._loop
            has_clients = bool(self._rooms.get(room_id))

        if not has_clients or loop is None or loop.is_closed() or not loop.is_running():
            return

        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None

        if running is loop:
            loop.create_task(self.broadcast_room(room_id, event))
        else:
            asyncio.run_coroutine_threadsafe(self.broadcast_room(room_id, event), loop)

    async def connect_notifications(self, user_id: int, websocket: WebSocket) -> None:
        await websocket.accept()
        with self._lock:
            self._notifications[user_id].add(websocket)
        await websocket.send_json({"type": "connected", "user_id": user_id})

    async def disconnect_notifications(self, user_id: int, websocket: WebSocket) -> None:
        with self._lock:
            sockets = self._notifications.get(user_id)
            if sockets:
                sockets.discard(websocket)
                if not sockets:
                    self._notifications.pop(user_id, None)

    async def broadcast_users(self, user_ids: Iterable[int], event: dict[str, Any]) -> None:
        targets: list[tuple[int, WebSocket]] = []
        with self._lock:
            for user_id in set(user_ids):
                for ws in self._notifications.get(user_id, ()):
                    targets.append((user_id, ws))

        if not targets:
            return

        stale: list[tuple[int, WebSocket]] = []
        for user_id, ws in targets:
            try:
                await ws.send_json(event)
            except Exception:
                stale.append((user_id, ws))

        for user_id, ws in stale:
            await self.disconnect_notifications(user_id, ws)

    def broadcast_users_sync(self, user_ids: Iterable[int], event: dict[str, Any]) -> None:
        """Schedule a user-notification broadcast safely from sync routes or worker threads."""

        ids = list(set(user_ids))
        if not ids:
            return

        with self._lock:
            loop = self._loop
            has_clients = any(self._notifications.get(uid) for uid in ids)

        if not has_clients or loop is None or loop.is_closed() or not loop.is_running():
            return

        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None

        if running is loop:
            loop.create_task(self.broadcast_users(ids, event))
        else:
            asyncio.run_coroutine_threadsafe(self.broadcast_users(ids, event), loop)

    def broadcast_all_notifications_sync(self, event: dict[str, Any]) -> None:
        """Broadcast an alert notification to all currently connected notification clients."""

        with self._lock:
            ids = list(self._notifications.keys())
        if ids:
            self.broadcast_users_sync(ids, event)

    def reset(self) -> None:
        with self._lock:
            self._rooms.clear()
            self._notifications.clear()


ws_manager = ConnectionManager()
