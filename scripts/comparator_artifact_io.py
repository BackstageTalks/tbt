"""Stream comparator JSON in bounded groups while using the fast JSON encoder."""
import gzip
from itertools import islice
import json


_OPTIONS = {"ensure_ascii": False, "allow_nan": False, "separators": (",", ":")}
_GROUP_SIZE = 256


def _write_json(handle, value, clean, depth=0):
    if (isinstance(value, dict) and depth < 3 and len(value) <= _GROUP_SIZE
            and all(isinstance(key, str) for key in value)):
        handle.write("{")
        for index, (key, item) in enumerate(value.items()):
            if index:
                handle.write(",")
            handle.write(json.dumps(key, **_OPTIONS) + ":")
            _write_json(handle, item, clean, depth + 1)
        handle.write("}")
    elif isinstance(value, dict) and len(value) > _GROUP_SIZE:
        handle.write("{")
        items = iter(value.items())
        for offset in range(0, len(value), _GROUP_SIZE):
            if offset:
                handle.write(",")
            handle.write(json.dumps(clean(dict(islice(items, _GROUP_SIZE))), **_OPTIONS)[1:-1])
        handle.write("}")
    elif isinstance(value, list) and len(value) > _GROUP_SIZE:
        handle.write("[")
        for offset in range(0, len(value), _GROUP_SIZE):
            if offset:
                handle.write(",")
            group = value[offset:offset + _GROUP_SIZE]
            handle.write(json.dumps(clean(group), **_OPTIONS)[1:-1])
        handle.write("]")
    else:
        handle.write(json.dumps(clean(value), **_OPTIONS))


def write_comparator_artifact(path, artifact, *, clean):
    temporary = path.with_suffix(".tmp")
    try:
        with gzip.open(temporary, "wt", encoding="utf-8", compresslevel=6) as handle:
            _write_json(handle, artifact, clean)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
