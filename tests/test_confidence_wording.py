"""Owner, 2 January 2027: the model's confidence reads "dôvera", never "istota". Legal and FAQ sentences about certainty keep their word."""
import json
import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
OLD = re.compile(r"(?<![\wáéíóúýčďľňřšťž])j?istot[ayu](?!\w)", re.I)


def test_application_says_dovera():
    app = (WEB / "app.js").read_text(encoding="utf-8")
    assert not OLD.search(app)
    assert "lcopy('CONFIDENCE','DÔVERA','DŮVĚRA')" in app and "lcopy('Model confidence','Dôvera modelu','Důvěra modelu')" in app


def test_other_languages_translate_the_new_words():
    for lang in ("de", "hu", "pl"):
        words = json.loads((WEB / "locales" / f"{lang}.json").read_text(encoding="utf-8"))
        for key in ("DÔVERA", "Dôvera", "Dôvera modelu", "DŮVĚRA", "Důvěra"):
            assert words[key] and words[key] != key
        assert "Istota" not in words and "ISTOTA" not in words


def test_certainty_keeps_its_meaning():
    assert "Predikcia je informácia, nie istota" in (WEB / "config" / "site-content.json").read_text(encoding="utf-8")
