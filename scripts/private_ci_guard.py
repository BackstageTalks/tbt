"""Run existing private PR diagnostics without publishing their data.

No external commands are added by this helper. The reviewed workflow supplies
the original fixed audit heredoc. Child stdout/stderr are discarded (including
tracebacks and GitHub workflow commands); only fixed PASS/FAIL markers leave
the process. This helper is not a security sandbox for untrusted PR code.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys

MAX_SCRIPT_BYTES = 1_000_000
TIMEOUTS = {
    "comparator-readback": 300,
    "comparator-name-variants": 300,
    "publication-guards": 360,
    "issued-offer-replay": 360,
    "comparator-second-pass": 300,
    "results-category-audit": 360,
    "canonical-identity-audit": 1260,
    "historical-ace-filter": 360,
    "farjat-receipt-audit": 360,
    "local-aces-roi": 360,
    "cdb-lock-checkout": 300,
    "cdb-lock-app": 300,
    "cdb-lock-private": 300,
    "cdb-lock-parity": 60,
}
# Prevent reviewed child diagnostics from writing to the public runner command
# files or artifact/cache channels by accident. Existing read-only GH_TOKEN
# remains available only in the steps that already have that scope.
PRIVATE_OUTPUT_CHANNELS = {
    "GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY", "GITHUB_ENV", "GITHUB_PATH", "GITHUB_STATE",
    "ACTIONS_RUNTIME_TOKEN", "ACTIONS_RUNTIME_URL", "ACTIONS_RESULTS_URL",
    "ACTIONS_CACHE_URL", "ACTIONS_ID_TOKEN_REQUEST_TOKEN", "ACTIONS_ID_TOKEN_REQUEST_URL",
    "BLINQ_SCREENSHOTS",
}


def child_environment(parent):
    return {key: value for key, value in parent.items() if key not in PRIVATE_OUTPUT_CHANNELS}


def run_private(label, script, *, env=None, popen=subprocess.Popen):
    if (label not in TIMEOUTS or not isinstance(script, bytes)
            or not script.strip() or len(script) > MAX_SCRIPT_BYTES):
        print("PRIVATE_CHECK unavailable", file=sys.stderr)
        return 1
    try:
        # Keep the original program/command ordering and strict shell exit
        # semantics. Do not retain, parse, echo or upload any child output.
        with popen(["bash", "-s"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, env=child_environment(os.environ if env is None else env),
                   start_new_session=True) as proc:
            try:
                proc.communicate(input=b"set -euo pipefail\n" + script, timeout=TIMEOUTS[label])
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
                print(f"PRIVATE_CHECK {label} FAIL")
                return 1
            if proc.returncode:
                print(f"PRIVATE_CHECK {label} FAIL")
                return 1
    except Exception:
        # Error detail can itself contain private data or a path.
        print(f"PRIVATE_CHECK {label} FAIL")
        return 1
    print(f"PRIVATE_CHECK {label} PASS")
    return 0


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in TIMEOUTS:
        print("PRIVATE_CHECK unavailable", file=sys.stderr)
        return 1
    try:
        body = sys.stdin.buffer.read(MAX_SCRIPT_BYTES + 1)
    except Exception:
        print("PRIVATE_CHECK unavailable", file=sys.stderr)
        return 1
    return run_private(sys.argv[1], body)


if __name__ == "__main__":
    raise SystemExit(main())
