"""Resolve morning admin switches and retain the last verified response privately."""
import json
import os
import sys
import time
from http.client import HTTPException
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

from tbt.services.media_storage import _blob_service, _container_name
from tbt.services.offer_flags import BY_KEY


class NoRedirect(HTTPRedirectHandler):
    # Keep the worker credential on the configured endpoint, as with curl without -L.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def validated(payload):
    flags = payload["env"]
    if payload.get("ok") is not True or not isinstance(flags, dict):
        raise ValueError("Invalid flag response")
    # A serving API or cached copy older than this checkout may still send a
    # removed switch. Never export it, and never lose the other switches over it.
    flags = {key: value for key, value in flags.items() if key in BY_KEY}
    for value in flags.values():
        if not isinstance(value, str) or any(c in value for c in "\r\n\x00"):
            raise ValueError("Invalid offer flag")
    return flags


def resolve(fetch, load, save, sleep=time.sleep, source=None):
    for attempt in range(3):
        try:
            flags = validated(fetch())
        except (OSError, HTTPException, ValueError, KeyError, TypeError) as exc:
            status = getattr(exc, "code", None) or type(exc).__name__
            print(f"Admin offer flags attempt {attempt + 1} failed ({status})", file=sys.stderr)
            if attempt < 2:
                sleep((2, 5)[attempt])
            continue
        save({"ok": True, "env": flags})
        if source is not None:
            source.append("admin")
        return flags
    print("::warning::Admin offer flags stale", file=sys.stderr)
    try:
        cached = validated(load())
        if source is not None:
            source.append("cache")
        return cached
    except Exception as exc:
        # Never block the morning offer: no cache -> GitHub Variables unchanged.
        print(f"::warning::Admin offer flags unavailable; using GitHub Variables ({type(exc).__name__})",
              file=sys.stderr)
        return {}


def main(url, output):
    request = Request(url, headers={"X-Blinq-Worker-Token": os.environ["BLINQ_SHARED_API_BUDGET_TOKEN"]})

    client = build_opener(NoRedirect())

    def fetch():
        with client.open(request, timeout=15) as response:
            return json.load(response)

    def cache(data=None):
        with _blob_service() as service:
            container = service.get_container_client(_container_name())
            if container.get_container_properties().public_access:
                raise RuntimeError("Offer flags require private storage")
            blob = container.get_blob_client("admin/offer-flags-last.json")
            if data is None:
                return json.loads(blob.download_blob().readall())
            blob.upload_blob(json.dumps(data).encode(), overwrite=True)

    def save(data):
        try:
            cache(data)
        except Exception:
            print("::warning::Admin offer flags cache write failed", file=sys.stderr)

    source = []
    flags = resolve(fetch, cache, save, source=source)
    print(source[0] if source else "fallback")
    Path(output).write_text("".join(f"{key}={value}\n" for key, value in flags.items()), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
