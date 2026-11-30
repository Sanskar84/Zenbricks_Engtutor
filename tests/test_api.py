from fastapi.testclient import TestClient

from app import create_app
from test_engine import FakeProvider


def test_health_and_static_ui():
    with TestClient(create_app(FakeProvider())) as client:
        assert client.get("/api/health").json() == {"status": "ok", "configured": True}
        assert "Find your" in client.get("/").text
        assert client.get("/static/app.js").status_code == 200


def test_websocket_round_trip_and_reset():
    with TestClient(create_app(FakeProvider())) as client:
        with client.websocket_connect("/ws") as ws:
            assert ws.receive_json()["type"] == "connected"
            ws.send_json({"type": "turn", "request_id": 1, "text": "Hello"})
            events = [ws.receive_json() for _ in range(5)]
            assert [e["type"] for e in events] == ["transcript", "status", "reply", "status", "audio"]
            ws.send_json({"type": "reset", "request_id": 2})
            assert ws.receive_json()["turns"] == 0


def test_unrelated_browser_origin_rejected():
    from starlette.websockets import WebSocketDisconnect
    import pytest
    with TestClient(create_app(FakeProvider())) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws", headers={"Origin": "https://unrelated.example"}):
                pass


def test_missing_key_is_visible_without_faking_a_conversation():
    provider = FakeProvider()
    provider.configured = False
    with TestClient(create_app(provider)) as client:
        assert client.get("/api/health").json()["configured"] is False
        with client.websocket_connect("/ws") as ws:
            assert ws.receive_json() == {"type": "connected", "configured": False}
