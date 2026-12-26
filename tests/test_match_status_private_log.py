import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import yaml

import health_morning as health

WORKFLOW = Path(__file__).parents[1] / ".github/workflows/match-status.yml"
PAYLOAD = {"schema": 1, "due": 2, "degraded": False, "provider_errors": {"near": 1},
           "rollover_issued_rows": [{"row": {"selection": "Secret Player Over 3.5"}}],
           "brackets": {"status": "verified", "pairs": {"17": "Secret Player"}, "prediction_diagnostics": {
               "fallback_candidates": 5, "fallback_frozen": 2, "budget_stop_reason": "pair_limit",
               "inference_errors": {"ValueError": 1}, "last_pair": "Secret Player", "rows": ["Secret Player"]}},
           "statuses": {"17": {"winner_id": "Secret Player"}}}


@pytest.mark.parametrize("code,body", [(200, json.dumps(PAYLOAD)), (503, json.dumps(PAYLOAD)), (502, "Secret Player")])
@pytest.mark.parametrize("archive_env,retained", [
    ({}, False),
    ({"BLINQ_ACTUAL_START_ARCHIVE_ENABLED": "false", "GITHUB_REF": "refs/heads/main"}, False),
    ({"BLINQ_ACTUAL_START_ARCHIVE_ENABLED": "true", "GITHUB_REF": "refs/heads/topic"}, False),
    ({"BLINQ_ACTUAL_START_ARCHIVE_ENABLED": "true", "GITHUB_REF": "refs/heads/main"}, True),
])
def test_public_log_has_counters_but_no_picks(tmp_path, code, body, archive_env, retained):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.headers["X-Blinq-Worker-Token"] == "synthetic"
            assert self.headers.get("X-Blinq-Actual-Start-Archive") == ("true" if retained else None)
            self.send_response(code)
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *args):
            pass

    steps = yaml.safe_load(WORKFLOW.read_text())["jobs"]["match-status"]["steps"]
    script = next(s["run"] for s in steps if s.get("name", "").startswith("Reconcile upcoming"))
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30, env={
            "PATH": os.environ["PATH"], "RUNNER_TEMP": str(tmp_path), "BLINQ_LIVE_WORKER_TOKEN": "synthetic",
            "BLINQ_BASE_URL": f"http://127.0.0.1:{server.server_port}", "NO_PROXY": "127.0.0.1",
            **archive_env})
    finally:
        server.shutdown()
        server.server_close()
    assert (done.returncode == 0) is (code == 200)
    assert "Secret" not in done.stdout + done.stderr
    if retained:
        private_response = tmp_path / "match-status.json"
        assert private_response.read_text() == body
        assert private_response.stat().st_mode & 0o777 == 0o600
        cleanup = next(s["run"] for s in steps if s.get("name") == "Remove protected match status response")
        subprocess.run(["bash", "-c", cleanup], check=True, env={"PATH": os.environ["PATH"], "RUNNER_TEMP": str(tmp_path)})
    assert not list(tmp_path.iterdir())
    if body.startswith("{"):
        printed = json.loads(done.stdout.splitlines()[0])
        diagnostics = printed.pop("brackets")
        assert printed == {"schema": 1, "due": 2, "degraded": False, "provider_errors": {"near": 1}}
        assert diagnostics == {"prediction_diagnostics": {
            "fallback_candidates": 5, "fallback_frozen": 2, "budget_stop_reason": "pair_limit",
            "inference_errors": {"ValueError": 1}}}
        # The morning health check reads exactly this public line.
        line = "match-status\tstep\t2026-12-23T07:00:00Z " + json.dumps(
            {**printed, "brackets_readback_verified": True, "brackets": diagnostics})
        diag, _, invalid = health.match_status_report(line)
        assert diag == diagnostics["prediction_diagnostics"] and not invalid
