"""Shared read-only contract for web release assets used by deploy scripts.

Keep the committed source tree unchanged; optimizer and stamper operate on
staging artifacts at deployment time.
"""
from __future__ import annotations

import json
from html import unescape
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
import posixpath
import re
from urllib.parse import urlsplit

OPTIMIZED_ASSETS = ("app.js", "blinq-app.css")
# The original four remain required and readable in legacy deployment stamps.
# New deployments discover every local script/stylesheet in the entrypoints.
DEPLOYED_ASSETS = ("blinq-app.css", "app.js", "auth.js", "responsive.js")
DEPLOYMENT_MANIFEST_VERSION = 2
ENTRYPOINTS = ("index.html", "match-popout.html", "auth/action/index.html")


def _asset_name(url: str, entrypoint: str, suffix: str) -> str | None:
    parsed = urlsplit(unescape(url))
    if parsed.scheme or parsed.netloc or not parsed.path.endswith(suffix):
        return None
    # Resolve only ordinary static paths inside web/, never API/data URLs or
    # encoded traversal. The HTML itself is committed source, not user input.
    if "\\" in parsed.path or "%" in parsed.path:
        raise ValueError(f"Unsupported local asset path: {parsed.path}")
    path = parsed.path.lstrip("/") if parsed.path.startswith("/") else str(PurePosixPath(entrypoint).parent / parsed.path)
    path = posixpath.normpath(path)
    if path.startswith(("../", "api/")) or path in (".", ".."):
        raise ValueError(f"Asset outside the static web root: {parsed.path}")
    return path


class _AssetReferences(HTMLParser):
    """Locate exact attribute spans without rewriting unrelated HTML or URLs."""

    def __init__(self, html: str, entrypoint: str):
        super().__init__(convert_charrefs=False)
        self.entrypoint = entrypoint
        self.offsets = [0]
        self.references: list[tuple[int, int, str, str]] = []
        for line in html.splitlines(keepends=True):
            self.offsets.append(self.offsets[-1] + len(line))
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "script":
            attribute, suffix = "src", ".js"
        elif tag == "link" and "stylesheet" in str(values.get("rel") or "").lower().split():
            attribute, suffix = "href", ".css"
        else:
            return
        url = values.get(attribute)
        if not url:
            return
        name = _asset_name(url, self.entrypoint, suffix)
        if name is None:
            return
        raw = self.get_starttag_text()
        pattern = re.compile(r'''([^\s"'<>/=]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))''')
        matches = [match for match in pattern.finditer(raw) if match.group(1).lower() == attribute]
        if len(matches) != 1:
            raise ValueError(f"Ambiguous {attribute} in {self.entrypoint}")
        match = matches[0]
        group = next(i for i in (2, 3, 4) if match.group(i) is not None)
        line, column = self.getpos()
        offset = self.offsets[line - 1] + column
        self.references.append((offset + match.start(group), offset + match.end(group), name, match.group(group)))

    handle_startendtag = handle_starttag


def asset_references(html: str, entrypoint: str = "index.html") -> list[tuple[int, int, str, str]]:
    return _AssetReferences(html, entrypoint).references


def remove_deployment_query(url: str) -> str:
    """Remove only our cache key, preserving other query/fragment bytes."""
    base, fragment_sep, fragment = url.partition("#")
    path, query_sep, query = base.partition("?")
    if not query_sep:
        return url
    parts = re.split(r"(&amp;|&)", query)
    kept = []
    removed = False
    for i in range(0, len(parts), 2):
        if re.fullmatch(r"deploy=[0-9a-f]{12,40}", parts[i]):
            removed = True
            continue
        kept.append((parts[i - 1] if i else "", parts[i]))
    if not removed:
        return url
    remaining = "".join((sep if i else "") + value for i, (sep, value) in enumerate(kept))
    return path + ("?" + remaining if remaining else "") + fragment_sep + fragment


def version_asset_url(url: str, sha: str) -> str:
    clean = remove_deployment_query(url)
    base, fragment_sep, fragment = clean.partition("#")
    join = ("&amp;" if "&amp;" in base else "&") if "?" in base else "?"
    if base.endswith("?"):
        join = ""
    return base + join + "deploy=" + sha[:12] + fragment_sep + fragment


def stamp_html(html: str, sha: str, entrypoint: str = "index.html") -> str:
    html = re.sub(r'[ \t]*<meta name="blinq-deployment-sha" content="[0-9a-f]+"[ \t]*/>[ \t]*\r?\n?', "", html)
    title = re.search(r"([ \t]*)<title\b", html)
    if title is None or 'name="blinq-deployment-sha"' in html:
        raise ValueError(f"Missing title or duplicated deployment marker: {entrypoint}")
    indent = title.group(1)
    html = html[:title.start()] + f'{indent}<meta name="blinq-deployment-sha" content="{sha}" />\n' + html[title.start():]
    for start, end, _, url in reversed(asset_references(html, entrypoint)):
        html = html[:start] + version_asset_url(url, sha) + html[end:]
    return html


def read_release(web: Path) -> dict:
    """Read the existing release manifest; do not synthesize defaults."""
    return json.loads((web / "release.json").read_text(encoding="utf-8"))
