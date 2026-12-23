import importlib.util
import io
from pathlib import Path
from urllib.error import HTTPError

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


@pytest.fixture
def archive(monkeypatch):
    spec = importlib.util.spec_from_file_location("archive_409", SCRIPTS / "propline_archive.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.time, "sleep", lambda _seconds: None)
    return module


def _replies(module, monkeypatch, replies):
    sent = []

    def send(request, timeout):
        sent.append(request.data)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(module.urllib.request, "urlopen", send)
    return sent


def _http(code):
    return HTTPError("offline", code, "", {}, None)


def test_paid_odds_survive_a_moved_branch(archive, monkeypatch):
    sent = _replies(archive, monkeypatch, [_http(409), io.BytesIO(b'{"content": {}}')])
    assert archive.github("x", "PUT", b"body") == {"content": {}}
    assert sent == [b"body", b"body"]


@pytest.mark.parametrize("codes,calls", [([409] * 4, 4), ([422], 1), ([403], 1)])
def test_lasting_conflict_and_refusals_still_fail(archive, monkeypatch, codes, calls):
    sent = _replies(archive, monkeypatch, [_http(code) for code in codes])
    with pytest.raises(RuntimeError, match=f"HTTP {codes[0]}"):
        archive.github("x", "PUT", b"body")
    assert len(sent) == calls
