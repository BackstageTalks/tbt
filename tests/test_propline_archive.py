import hashlib
import io
from unittest import mock
from urllib.error import HTTPError

import propline_archive as archive


def test_git_blob_sha_uses_nul_byte():
    assert archive.blob_sha(b"test") == hashlib.sha1(b"blob 4" + bytes([0]) + b"test").hexdigest()


def test_persistence_retries_transient_github_503():
    response = mock.MagicMock()
    response.__enter__.return_value = io.BytesIO(b'{"sha": "a"}')
    broken = HTTPError("https://api.github.com/x", 503, "unavailable", {}, None)
    with mock.patch.object(archive.urllib.request, "urlopen", side_effect=[broken, response]) as send, \
            mock.patch.object(archive.time, "sleep") as nap:
        assert archive.github("research/test.json.gz") == {"sha": "a"}
    assert send.call_count == 2
    nap.assert_called_once()
