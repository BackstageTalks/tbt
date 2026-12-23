"""Candidate training profiles, defined once for the audit, the fit and the Admin.

Dependency-free on purpose: the web API and light scripts import it without
loading scikit-learn. A profile missing here is rejected everywhere.
"""
from __future__ import annotations

VERSION_PREFIXES = {
    "top-7.2.1": "v7.2.1-",
    "accuracy-7.2.2": "v7.2.2-",
    "boost-7.2.3": "v7.2.3-",
}
RESEARCH_PROFILES = frozenset(VERSION_PREFIXES)
TRAINING_PROFILES = RESEARCH_PROFILES | {"standard"}
RESEARCH_VERSION_PREFIXES = tuple(VERSION_PREFIXES.values())
LEARNING_WINDOW_START = {
    "top-7.2.1": "2024-01-01",
    "accuracy-7.2.2": "2024-01-01",
    "boost-7.2.3": "2022-01-01",
}
# 7.2.3: more capacity, two more seasons of labels and a short, recent
# calibration block. Evidence: docs/CANDIDATE_723.md.
BOOST_723_PARAMS = {"learning_rate": .04, "max_iter": 1000, "max_leaf_nodes": 31, "max_features": .3}
CALIBRATION_723_DAYS = 60
