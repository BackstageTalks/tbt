from pathlib import Path
yaml = __import__("pytest").importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]


def _walk(node, path, bad):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "env" and value is None:
                bad.append(path)
            _walk(value, f"{path}/{key}", bad)
    elif isinstance(node, list):
        for item in node:
            _walk(item, path, bad)


def test_no_workflow_has_empty_env_block():
    bad = []
    for wf in (ROOT / ".github/workflows").glob("*.yml"):
        _walk(yaml.safe_load(wf.read_text()), wf.name, bad)
    assert bad == []
