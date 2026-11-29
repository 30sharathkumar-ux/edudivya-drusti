from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
from starlette.websockets import WebSocketDisconnect

from app.models.alert import Alert
from app.models.watch import Watch
from app.models.watch_history import WatchHistory
from app.services import alert_service


def flight_rule(days: int = 60) -> dict:
    return {
        "origin": "BLR",
        "destination": "PAT",
        "travel_date": (date.today() + timedelta(days=days)).isoformat(),
        "condition": "below",
        "target_price": 6000,
        "currency": "INR",
    }


def create_room(client, headers, name: str = "Family") -> dict:
    response = client.post("/api/v1/rooms", json={"name": name}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def create_watch(client, headers, room_id: int) -> dict:
    response = client.post(
        f"/api/v1/watches?room_id={room_id}",
        json={"watch_type": "flight", "rule": flight_rule()},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_room_level_authorization(client, user_a, user_b):
    room = create_room(client, user_a["headers"])
    watch = create_watch(client, user_a["headers"], room["id"])

    assert client.get(f"/api/v1/rooms/{room['id']}", headers=user_b["headers"]).status_code == 403
    assert client.get("/api/v1/rooms", headers=user_b["headers"]).json() == []
    assert client.get(f"/api/v1/watches?room_id={room['id']}", headers=user_b["headers"]).status_code == 403
    assert client.get(f"/api/v1/watches/{watch['id']}", headers=user_b["headers"]).status_code == 403
    assert client.get(f"/api/v1/alerts?room_id={room['id']}", headers=user_b["headers"]).status_code == 403
    assert (
        client.delete(f"/api/v1/watches/{watch['id']}", headers=user_b["headers"]).status_code
        == 403
    )


def test_account_wide_lists_and_watch_history(client, db, user_a, user_b):
    response = client.post(
        "/api/v1/rooms",
        json={"name": "Family", "description": "Trip planning and Papa's stocks"},
        headers=user_a["headers"],
    )
    assert response.status_code == 201, response.text
    room = response.json()
    assert room["description"] == "Trip planning and Papa's stocks"
    assert room["members"][0]["name"] == "Asha"

    watch = create_watch(client, user_a["headers"], room["id"])
    db.add(
        WatchHistory(
            watch_id=watch["id"],
            observed_value=5640,
            observed_data={"currency": "INR"},
        )
    )
    db.add(
        Alert(
            room_id=room["id"],
            watch_id=watch["id"],
            title="Flight fare dropped: BLR → PAT",
            observed_value="₹5,640",
            sources_json=[],
            verification_status="not_applicable",
            event_key="account-wide-event",
        )
    )
    db.commit()

    watches = client.get("/api/v1/watches", headers=user_a["headers"])
    assert watches.status_code == 200, watches.text
    body = watches.json()
    assert [item["id"] for item in body] == [watch["id"]]
    assert body[0]["latest_value"] == 5640
    assert body[0]["history"][-1]["observed_value"] == 5640

    alerts = client.get("/api/v1/alerts", headers=user_a["headers"])
    assert alerts.status_code == 200, alerts.text
    assert [item["watch_id"] for item in alerts.json()] == [watch["id"]]

    filtered = client.get(
        f"/api/v1/alerts?watch_id={watch['id']}", headers=user_a["headers"]
    )
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1

    # Another account sees no rooms, watches or alerts.
    assert client.get("/api/v1/watches", headers=user_b["headers"]).json() == []
    assert client.get("/api/v1/alerts", headers=user_b["headers"]).json() == []


def test_unauthenticated_requests_are_rejected(client):
    assert client.get("/api/v1/rooms").status_code == 401
    assert client.get("/api/v1/watches?room_id=1").status_code == 401


def test_duplicate_registration_conflicts(client, user_a):
    response = client.post(
        "/api/v1/auth/register",
        json={"name": "Asha", "email": "asha@example.com", "password": "password123"},
    )
    assert response.status_code == 409


def test_parse_endpoint_returns_structured_rule(client, user_a):
    response = client.post(
        "/api/v1/watches/parse",
        json={"text": "@Nazar Bangalore se Patna 30 Nov 2027 flight 6000 se kam ho toh batao"},
        headers=user_a["headers"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["understood"] is True
    assert body["rule"]["origin"] == "BLR"
    assert body["rule"]["travel_date"] == "2027-11-30"


def test_join_room_with_invite_code(client, user_a, user_b):
    room = create_room(client, user_a["headers"])
    invite = client.post(f"/api/v1/rooms/{room['id']}/invite", headers=user_a["headers"]).json()
    assert invite["invite_code"] == room["invite_code"]
    assert "wa.me" in invite["whatsapp_url"]

    joined = client.post(
        f"/api/v1/rooms/join/{invite['invite_code']}", headers=user_b["headers"]
    )
    assert joined.status_code == 200
    assert joined.json()["my_role"] == "member"
    members = client.get(f"/api/v1/rooms/{room['id']}/members", headers=user_b["headers"]).json()
    assert len(members) == 2


def _seed_alert(client, db, user) -> tuple[dict, dict]:
    room = create_room(client, user["headers"])
    watch = create_watch(client, user["headers"], room["id"])
    alert = Alert(
        room_id=room["id"],
        watch_id=watch["id"],
        title="Flight fare dropped: BLR → PAT",
        observed_value="₹5,640",
        explanation="Fares often soften closer to the date.",
        sources_json=[],
        verification_status="not_applicable",
        event_key="test-event-1",
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return room, {"alert_id": alert.id, "watch_id": watch["id"]}


def test_room_message_can_vote_with_nazar_mention(client, db, user_a):
    room, seeded = _seed_alert(client, db, user_a)

    response = client.post(
        f"/api/v1/rooms/{room['id']}/messages",
        json={"message_text": "@Nazar YES"},
        headers=user_a["headers"],
    )

    assert response.status_code == 201, response.text
    assert response.json()["bot_reply"]["action"] == "vote_cast"
    assert response.json()["bot_reply"]["alert_id"] == seeded["alert_id"]
    assert response.json()["bot_reply"]["choice"] == "yes"


def test_vote_creation_and_update(client, db, user_a):
    room, seeded = _seed_alert(client, db, user_a)
    alert_id = seeded["alert_id"]

    first = client.post(
        f"/api/v1/alerts/{alert_id}/vote", json={"choice": "yes"}, headers=user_a["headers"]
    )
    assert first.status_code == 200, first.text
    assert first.json()["yes"] == 1
    assert first.json()["my_vote"] == "yes"

    second = client.post(
        f"/api/v1/alerts/{alert_id}/vote", json={"choice": "wait"}, headers=user_a["headers"]
    )
    body = second.json()
    assert body["yes"] == 0
    assert body["wait"] == 1
    assert body["total_votes"] == 1
    assert body["total_members"] == 1

    tally = client.get(f"/api/v1/alerts/{alert_id}/votes", headers=user_a["headers"]).json()
    assert tally["wait"] == 1
    assert tally["my_vote"] == "wait"


def test_non_member_cannot_vote(client, db, user_a, user_b):
    room, seeded = _seed_alert(client, db, user_a)
    response = client.post(
        f"/api/v1/alerts/{seeded['alert_id']}/vote",
        json={"choice": "yes"},
        headers=user_b["headers"],
    )
    assert response.status_code == 403


def test_booked_completion_stops_future_checks(client, db, user_a):
    room, seeded = _seed_alert(client, db, user_a)

    response = client.post(
        f"/api/v1/alerts/{seeded['alert_id']}/complete",
        json={"action": "booked"},
        headers=user_a["headers"],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["watch_status"] == "completed"
    assert body["booked_by"] == "Asha"

    watch = client.get(f"/api/v1/watches/{seeded['watch_id']}", headers=user_a["headers"]).json()
    assert watch["status"] == "completed"
    assert watch["next_check_at"] is None
    assert watch["booked_by_id"] == user_a["user"]["id"]

    # The scheduler must now skip this watch.
    db_watch = db.get(Watch, seeded["watch_id"])
    from app.services.monitoring_service import check_watch

    result = check_watch(db, db_watch, force=True)
    assert result["status"] == "skipped"


def test_websocket_rejects_unauthenticated_and_non_member(client, user_a, user_b):
    room = create_room(client, user_a["headers"])

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/api/v1/ws/rooms/{room['id']}"):
            pass

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/api/v1/ws/rooms/{room['id']}?token=invalid"):
            pass

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            f"/api/v1/ws/rooms/{room['id']}?token={user_b['token']}"
        ):
            pass

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/v1/ws/notifications"):
            pass


def test_websocket_room_chat_saves_and_broadcasts_to_members(client, user_a, user_b):
    room = create_room(client, user_a["headers"])
    invite = client.post(f"/api/v1/rooms/{room['id']}/invite", headers=user_a["headers"]).json()
    client.post(f"/api/v1/rooms/join/{invite['invite_code']}", headers=user_b["headers"])

    with client.websocket_connect(
        f"/api/v1/ws/rooms/{room['id']}?token={user_a['token']}"
    ) as ws_a:
        connected_a = ws_a.receive_json()
        assert connected_a["type"] == "connected"
        assert connected_a["room_id"] == room["id"]
        assert user_a["user"]["id"] in connected_a["online_user_ids"]

        with client.websocket_connect(
            f"/api/v1/ws/rooms/{room['id']}?token={user_b['token']}"
        ) as ws_b:
            connected_b = ws_b.receive_json()
            assert connected_b["type"] == "connected"
            assert set(connected_b["online_user_ids"]) == {
                user_a["user"]["id"],
                user_b["user"]["id"],
            }
            presence_a = ws_a.receive_json()
            assert presence_a["type"] == "presence"

            ws_a.send_json({"type": "ping"})
            assert ws_a.receive_json() == {"type": "pong"}

            ws_a.send_json(
                {
                    "type": "message",
                    "message_text": "@Nazar Tata Motors 5% gir jaye toh batao",
                }
            )

            events_a = [ws_a.receive_json(), ws_a.receive_json(), ws_a.receive_json()]
            events_b = [ws_b.receive_json(), ws_b.receive_json(), ws_b.receive_json()]

            assert [e["type"] for e in events_a] == ["message", "message", "watch_created"]
            assert [e["type"] for e in events_b] == ["message", "message", "watch_created"]
            assert events_b[0]["message"]["message_text"] == "@Nazar Tata Motors 5% gir jaye toh batao"
            assert events_b[0]["message"]["sender_name"] == "Asha"
            assert events_b[1]["message"]["sender_id"] is None
            assert events_b[1]["message"]["message_type"] == "bot"
            assert json.loads(events_b[1]["message"]["message_text"])["action"] == "watch_created"

    messages = client.get(
        f"/api/v1/rooms/{room['id']}/messages", headers=user_a["headers"]
    ).json()
    assert len(messages) == 2
    watches = client.get(f"/api/v1/watches?room_id={room['id']}", headers=user_a["headers"]).json()
    assert len(watches) == 1
    assert watches[0]["watch_type"] == "stock"


def test_rest_message_and_fare_alert_broadcast_over_websocket(client, db, user_a, user_b):
    room = create_room(client, user_a["headers"])
    invite = client.post(f"/api/v1/rooms/{room['id']}/invite", headers=user_a["headers"]).json()
    client.post(f"/api/v1/rooms/join/{invite['invite_code']}", headers=user_b["headers"])
    watch = create_watch(client, user_a["headers"], room["id"])

    with (
        client.websocket_connect(f"/api/v1/ws/rooms/{room['id']}?token={user_b['token']}") as ws_room,
        client.websocket_connect(f"/api/v1/ws/notifications?token={user_b['token']}") as ws_notif,
    ):
        assert ws_room.receive_json()["type"] == "connected"
        assert ws_notif.receive_json()["type"] == "connected"

        res = client.post(
            f"/api/v1/rooms/{room['id']}/messages",
            json={"message_text": "Checking fares soon"},
            headers=user_a["headers"],
        )
        assert res.status_code == 201
        rest_event = ws_room.receive_json()
        assert rest_event["type"] == "message"
        assert rest_event["message"]["message_text"] == "Checking fares soon"

        db_watch = db.get(Watch, watch["id"])
        alert = alert_service.create_alert(
            db,
            db_watch,
            title="Flight fare dropped: BLR → PAT",
            event_key="ws-fare-drop-1",
            observed_value_text="₹5,490",
            explanation="Fares dropped below target.",
            sources=[{"title": "Google Flights", "url": "https://www.google.com/travel/flights"}],
        )
        assert alert is not None

        room_msg_event = ws_room.receive_json()
        room_alert_event = ws_room.receive_json()
        notif_event = ws_notif.receive_json()

        assert room_msg_event["type"] == "message"
        assert room_msg_event["message"]["message_type"] == "bot"
        assert json.loads(room_msg_event["message"]["message_text"])["alert_id"] == alert.id

        assert room_alert_event["type"] == "alert"
        assert room_alert_event["alert"]["id"] == alert.id
        assert room_alert_event["alert"]["observed_value"] == "₹5,490"

        assert notif_event["type"] == "alert"
        assert notif_event["alert"]["id"] == alert.id

    messages = client.get(
        f"/api/v1/rooms/{room['id']}/messages", headers=user_b["headers"]
    ).json()
    assert any(
        m["message_type"] == "bot" and json.loads(m["message_text"]).get("alert_id") == alert.id
        for m in messages
    )


def test_vote_and_booked_completion_broadcast_over_websocket(client, db, user_a, user_b):
    room, seeded = _seed_alert(client, db, user_a)
    invite = client.post(f"/api/v1/rooms/{room['id']}/invite", headers=user_a["headers"]).json()
    client.post(f"/api/v1/rooms/join/{invite['invite_code']}", headers=user_b["headers"])

    with client.websocket_connect(f"/api/v1/ws/rooms/{room['id']}?token={user_b['token']}") as ws_b:
        assert ws_b.receive_json()["type"] == "connected"

        vote_res = client.post(
            f"/api/v1/alerts/{seeded['alert_id']}/vote",
            json={"choice": "yes"},
            headers=user_a["headers"],
        )
        assert vote_res.status_code == 200
        vote_event = ws_b.receive_json()
        assert vote_event["type"] == "vote_updated"
        assert vote_event["alert_id"] == seeded["alert_id"]
        assert vote_event["summary"]["yes"] == 1
        assert vote_event["summary"]["my_vote"] is None

        complete_res = client.post(
            f"/api/v1/alerts/{seeded['alert_id']}/complete",
            json={"action": "booked"},
            headers=user_a["headers"],
        )
        assert complete_res.status_code == 200
        msg_event = ws_b.receive_json()
        done_event = ws_b.receive_json()
        assert msg_event["type"] == "message"
        assert json.loads(msg_event["message"]["message_text"])["action"] == "watch_completed"
        assert done_event["type"] == "watch_completed"
        assert done_event["watch_id"] == seeded["watch_id"]


def test_health_endpoint_reports_provider_state_without_secrets(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["providers"]["serpapi"] == "missing_key"
    assert body["providers"]["websockets"] == "enabled"
    assert "nexconn" not in body["providers"]
    assert body["llm"]["provider"] == "openai"
    assert "demo_mode" not in body
    assert "SERPAPI_API_KEY" not in response.text
