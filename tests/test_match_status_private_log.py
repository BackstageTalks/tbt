import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).parents[1] / ".github/workflows/match-status.yml"
PAYLOAD = {"schema": 1, "due": 2, "degraded": False, "provider_errors": {"near": 1},
           "rollover_issued_rows": [{"row": {"selection": "Secret Player Over 3.5"}}],
           "statuses": {"17": {"winner_id": "Secret Player"}}}


@pytest.mark.parametrize("code,body", [(200, json.dumps(PAYLOAD)), (503, json.dumps(PAYLOAD)), (502, "Secret Player")])
def test_public_log_has_counters_but_no_picks(tmp_path, code, body):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.headers["X-Blinq-Worker-Token"] == "synthetic"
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
            "BLINQ_BASE_URL": f"http://127.0.0.1:{server.server_port}", "NO_PROXY": "127.0.0.1"})
    finally:
        server.shutdown()
        server.server_close()
    assert (done.returncode == 0) is (code == 200)
    assert "Secret" not in done.stdout + done.stderr
    assert not list(tmp_path.iterdir())
    if body.startswith("{"):
        assert json.loads(done.stdout.splitlines()[0]) == {
            "schema": 1, "due": 2, "degraded": False, "provider_errors": {"near": 1}}
