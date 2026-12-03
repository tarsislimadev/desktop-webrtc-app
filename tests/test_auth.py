import pytest

from desktop_webrtc.server.auth import issue_token, verify_token

SECRET = "a" * 40


def test_token_is_scoped_and_expires() -> None:
    token = issue_token(SECRET, "room_123", "viewer", ttl_seconds=60, now=1000)

    claims = verify_token(token, SECRET, now=1059)

    assert claims["room"] == "room_123"
    assert claims["role"] == "viewer"
    with pytest.raises(ValueError, match="expired"):
        verify_token(token, SECRET, now=1060)


def test_token_cannot_be_tampered_with_or_used_with_another_secret() -> None:
    token = issue_token(SECRET, "room", "host", now=1000)
    payload, signature = token.split(".")
    tampered = f"{payload[:-1]}{'A' if payload[-1] != 'A' else 'B'}.{signature}"

    with pytest.raises(ValueError, match="invalid token"):
        verify_token(tampered, SECRET, now=1001)
    with pytest.raises(ValueError, match="invalid token"):
        verify_token(token, "b" * 40, now=1001)


@pytest.mark.parametrize(
    ("room", "role", "ttl"),
    [("../other", "host", 30), ("room", "admin", 30), ("room", "viewer", 3601)],
)
def test_token_issuance_rejects_invalid_scope(room: str, role: str, ttl: int) -> None:
    with pytest.raises(ValueError):
        issue_token(SECRET, room, role, ttl_seconds=ttl)

