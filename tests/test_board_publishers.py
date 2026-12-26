"""Which GitHub workflow may send the table tennis and handball boards. Tokens are really signed; no network."""
import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from tbt.services import handball_board, tt_board

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)
SOURCES = [
    (tt_board, "1505577914", "BackstageTalks/TTBT"),
    (tt_board, "1513029311", "BackstageTalks/TTBT2"),
    (handball_board, "1505307224", "BackstageTalks/hbt"),
    (handball_board, "1513028887", "BackstageTalks/HBT2"),
]


@pytest.fixture(autouse=True)
def github_key(monkeypatch):
    client = SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key=KEY.public_key()))
    monkeypatch.setattr(jwt, "PyJWKClient", lambda *a, **k: client)


def token(board, number, name, key=KEY, **change):
    now = int(time.time())
    claims = {"iss": tt_board.ISSUER, "aud": board.AUDIENCE, "sub": f"repo:{name}:ref:refs/heads/main",
              "iat": now, "exp": now + 300, "repository_id": number, "ref": "refs/heads/main",
              "workflow_ref": f"{name}/.github/workflows/display.yml@refs/heads/main",
              "event_name": "workflow_dispatch"}
    return jwt.encode({**claims, **change}, key, algorithm="RS256")


@pytest.mark.parametrize("board,number,name", SOURCES)
def test_only_the_display_workflow_on_main_may_publish(board, number, name):
    assert board.publisher(token(board, number, name)) is True
    assert board.publisher(token(board, number, name, event_name="workflow_run")) is True
    path = f"{name}/.github/workflows/"
    for change in ({"ref": "refs/heads/other"}, {"event_name": "pull_request"}, {"event_name": "push"},
                   {"workflow_ref": path + "daily.yml@refs/heads/main"},
                   {"workflow_ref": path + "display.yml@refs/heads/other"},
                   {"workflow_ref": path.lower() + "display.yml@refs/heads/main"},
                   {"repository_id": "1"}, {"repository_id": int(number)}):
        assert board.publisher(token(board, number, name, **change)) is False, change


@pytest.mark.parametrize("board,number,name", SOURCES)
def test_id_and_name_must_belong_together_and_to_the_sport(board, number, name):
    for other, second, title in SOURCES:
        if title != name:
            assert board.publisher(token(board, number, title)) is False
            assert board.publisher(token(board, second, name)) is False
        if other is not board:
            assert board.publisher(token(board, second, title)) is False


@pytest.mark.parametrize("board,number,name", SOURCES)
def test_foreign_signature_audience_issuer_and_old_token_are_refused(board, number, name):
    for bad in (token(board, number, name, key=OTHER), token(board, number, name, aud="something-else"),
                token(board, number, name, iss="https://example.test"), token(board, number, name, exp=1)):
        with pytest.raises(jwt.PyJWTError):
            board.publisher(bad)
