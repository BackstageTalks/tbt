import pytest
from scripts.morning_offer_flags import resolve


@pytest.mark.parametrize("failures", [0, 1, 3])
def test_flags_recovery(failures):
    live = {"ok": True, "env": {"TBT_SETS_SUSPENDED": "true"}}
    cached = {"ok": True, "env": {"TBT_SETS_SUSPENDED": "false"}}
    responses = iter([None] * failures + [live])
    saved, delays = [], []

    def fetch():
        value = next(responses)
        if value is None:
            raise TimeoutError()
        return value

    result = resolve(fetch, lambda: cached, saved.append, delays.append)
    assert result == (cached if failures == 3 else live)["env"]
    assert saved == ([] if failures == 3 else [live])
    assert delays == [2, 5][:failures]


@pytest.mark.parametrize("failures", [1, 3])
def test_truncated_http_response_retries_or_restores_cache(failures):
    import io
    from http.client import HTTPResponse

    live = {"ok": True, "env": {"TBT_SETS_SUSPENDED": "true"}}
    cached = {"ok": True, "env": {"TBT_SETS_SUSPENDED": "false"}}
    calls, delays, saved, loaded = [], [], [], []

    class TruncatedSocket:
        def makefile(self, *args, **kwargs):
            return io.BytesIO(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n{}")

    def fetch():
        import json
        calls.append(True)
        if len(calls) <= failures:
            with HTTPResponse(TruncatedSocket()) as response:
                response.begin()
                return json.load(response)
        return live

    def load():
        loaded.append(True)
        return cached

    assert resolve(fetch, load, saved.append, delays.append) == (cached if failures == 3 else live)["env"]
    assert len(calls) == min(failures + 1, 3)
    assert delays == [2, 5][:failures]
    assert loaded == ([True] if failures == 3 else [])
    assert saved == ([] if failures == 3 else [live])


def test_morning_workflow_exports_media_container():
    from pathlib import Path
    import yaml

    workflow = yaml.safe_load((Path(__file__).resolve().parents[1] / ".github/workflows/data.yml").read_text(encoding="utf-8"))
    assert workflow["jobs"]["pipeline"]["env"]["BLINQ_MEDIA_CONTAINER"] == "${{ vars.BLINQ_MEDIA_CONTAINER }}"


def test_no_cache_never_blocks_morning_offer():
    def fetch():
        raise TimeoutError()

    def load():
        raise RuntimeError("Offer flags require private storage")

    assert resolve(fetch, load, lambda data: None, lambda seconds: None) == {}
