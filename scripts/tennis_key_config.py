"""Explicit single-account selection and offline configuration checks."""
import os
import sys

SLOTS = ("main", "B", "BT", "D", "K", "L", "M")
PREFIX = {"raptor": "RAPIDAPI_KEY", "abstract": "ASH"}


def secret_name(provider, slot="main"):
    if slot not in SLOTS or (provider == "abstract" and slot != "main"):
        raise ValueError("unknown account slot")
    return PREFIX[provider] + ("" if slot == "main" else "_" + slot)


def selected_key(provider, slot="main"):
    name = secret_name(provider, slot)
    value = os.environ.get(name, "")
    if not value or any(c.isspace() for c in value):
        raise ValueError("missing or malformed " + name)
    return value


def inventory(env):
    names = [secret_name(p, s) for p in PREFIX for s in (SLOTS if p == "raptor" else ("main",))]
    values = {n: env.get(n, "").strip() for n in names}
    return {n: "missing" if not v else "malformed" if any(c.isspace() for c in env[n])
            else "duplicate" if list(values.values()).count(v) > 1 else "present"
            for n, v in values.items()}


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        sample = {n: n for n in inventory({})}
        assert len(sample) == 8 and set(inventory(sample).values()) == {"present"}
        sample["RAPIDAPI_KEY_B"] = sample["ASH"]
        sample.pop("RAPIDAPI_KEY_BT")
        assert inventory(sample)["ASH"] == "duplicate"
        assert inventory(sample)["RAPIDAPI_KEY_BT"] == "missing"
        assert secret_name("abstract") == "ASH"
        for slot in SLOTS[1:]:
            try:
                secret_name("abstract", slot)
            except ValueError:
                continue
            raise AssertionError("secondary ASH account accepted")
        assert secret_name("raptor") == "RAPIDAPI_KEY"
        print("Offline tests passed")
    else:
        status = inventory(os.environ)
        for name, result in status.items():
            print("CONFIG", name, result)
        sys.exit(int(set(status.values()) != {"present"}))
