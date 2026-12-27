"""Exercise the actual Results copy/rendering with deterministic Node fixtures."""
from pathlib import Path
import subprocess


def test_results_prediction_terminology():
    root = Path(__file__).resolve().parents[1]
    subprocess.run(
        ["node", "--test", str(root / "tests/test_results_prediction_terminology.cjs")],
        cwd=root,
        check=True,
    )
