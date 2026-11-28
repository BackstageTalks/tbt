"""Shared rolling anonymous SMTP request limits, including callers without a trusted IP."""
import json
import time

from azure.core import MatchConditions
from .admin_storage import _table, AdminStorageUnavailable
from .auth_email import _AUTH_EMAIL_THROTTLE_TABLE, _resource_exists


def claim(client, *, window=300, client_limit=20, global_limit=300, table=None, clock=time.time):
    table = _table(_AUTH_EMAIL_THROTTLE_TABLE) if table is None else table
    for _ in range(8):
        try:
            try:
                old = table.get_entity(partition_key="anonymous-reset", row_key="rolling")
            except Exception as exc:
                if not (isinstance(exc, KeyError) or getattr(exc, "status_code", None) == 404):
                    raise
                old = None
            now = int(clock())
            rows = [r for r in json.loads(old["requests"]) if r[0] > now-window] if old else []
            if len(rows) >= global_limit or (client and sum(r[1] == client for r in rows) >= client_limit):
                return False
            rows.append([now, client])
            entity = {"PartitionKey": "anonymous-reset", "RowKey": "rolling",
                      "requests": json.dumps(rows, separators=(",", ":")), "expires_at": now+window}
            if old is None:
                table.create_entity(entity)
            else:
                table.update_entity(entity, mode="merge", etag=old.metadata["etag"],
                                    match_condition=MatchConditions.IfNotModified)
            return True
        except Exception as exc:
            if _resource_exists(exc) or getattr(exc, "status_code", None) == 412:
                continue
            raise AdminStorageUnavailable("Shared reset limiter unavailable") from exc
    return False
