from fastapi.testclient import TestClient

from desktop_webrtc.common.config import Settings
from desktop_webrtc.server.app import create_app
from desktop_webrtc.server.auth import issue_token

SECRET = "test-signaling-secret-which-is-long-enough"


def test_signaling_joins_authenticated_peers_and_relays_to_target() -> None:
    settings = Settings(signaling_secret=SECRET)
    app = create_app(settings)
    client = TestClient(app)
    host_token = issue_token(SECRET, "e2e-room", "host")
    viewer_token = issue_token(SECRET, "e2e-room", "viewer")

    with client.websocket_connect("/ws") as host:
        host.send_json({"type": "join", "token": host_token})
        host_joined = host.receive_json()
        assert host_joined["role"] == "host"

        with client.websocket_connect("/ws") as viewer:
            viewer.send_json({"type": "join", "token": viewer_token})
            viewer_joined = viewer.receive_json()
            assert viewer_joined["peers"] == [
                {"peer_id": host_joined["peer_id"], "role": "host"}
            ]
            assert host.receive_json()["type"] == "peer_joined"

            viewer.send_json(
                {
                    "type": "offer",
                    "receiver": host_joined["peer_id"],
                    "payload": {"sdp": "v=0"},
                }
            )
            relayed = host.receive_json()
            assert relayed["sender"] == viewer_joined["peer_id"]
            assert relayed["receiver"] == host_joined["peer_id"]
            assert relayed["payload"] == {"sdp": "v=0"}


def test_signaling_rejects_invalid_token() -> None:
    client = TestClient(create_app(Settings(signaling_secret=SECRET)))
    with client.websocket_connect("/ws") as websocket:
        websocket.send_json({"type": "join", "token": "invalid"})
        response = websocket.receive_json()
        assert response["type"] == "error"
        assert response["message"] == "invalid token"


def test_viewer_assets_are_served_with_the_signaling_app() -> None:
    client = TestClient(create_app(Settings(signaling_secret=SECRET)))

    assert "Short-lived viewer token" in client.get("/").text
    assert "createDataChannel" in client.get("/app.js").text
    assert client.get("/styles.css").status_code == 200

