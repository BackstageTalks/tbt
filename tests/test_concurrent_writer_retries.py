import importlib.util
import io
import sys
from pathlib import Path
from urllib.error import HTTPError

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import model_promotion_readiness as readiness


@pytest.fixture
def closeout(monkeypatch):
    spec = importlib.util.spec_from_file_location("closeout_409", SCRIPTS / "propline_nightly_closeout.py")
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


def test_paid_odds_survive_a_moved_branch(closeout, monkeypatch):
    sent = _replies(closeout, monkeypatch, [_http(409), io.BytesIO(b'{"content": {}}')])
    assert closeout.github("x", "PUT", b"body") == {"content": {}}
    assert sent == [b"body", b"body"]


@pytest.mark.parametrize("codes,calls", [([409] * 4, 4), ([422], 1), ([403], 1)])
def test_lasting_conflict_and_refusals_still_fail(closeout, monkeypatch, codes, calls):
    sent = _replies(closeout, monkeypatch, [_http(code) for code in codes])
    with pytest.raises(RuntimeError, match=f"HTTP {codes[0]}"):
        closeout.github("x", "PUT", b"body")
    assert len(sent) == calls


@pytest.mark.parametrize("errors,calls,ok", [
    (["Release bundle checksum mismatch for history-2022.parquet"], 2, True),
    (["Release bundle checksum mismatch for history-2022.parquet"] * 3, 3, False),
    (["GitHub release lookup failed: HTTP 403"], 1, False),
])
def test_history_download_waits_only_for_a_publication_in_progress(monkeypatch, errors, calls, ok):
    pending, seen, waits = list(errors), [], []

    class Store:
        def __init__(self, *_args):
            pass

        def download(self):
            seen.append(1)
            if pending:
                raise RuntimeError(pending.pop(0))

    monkeypatch.setattr(readiness, "ReleaseStore", Store)
    monkeypatch.setattr(readiness.time, "sleep", waits.append)
    monkeypatch.setattr(readiness, "load_partitions", lambda _path: ["match"])
    monkeypatch.setattr(readiness, "sanitize_history_identities", lambda rows: (rows, {}))
    if ok:
        assert readiness._load_history("private/repo") == ["match"]
    else:
        with pytest.raises(RuntimeError):
            readiness._load_history("private/repo")
    assert len(seen) == calls and len(waits) == calls - 1
