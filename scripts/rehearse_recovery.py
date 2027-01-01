"""Offline recovery rehearsal only. One instance per sport, day and stage.

Inputs describe already captured evidence. No provider, DB, publication,
notification or scheduling adapter is connected.
"""
from dataclasses import dataclass, field


@dataclass
class Rehearsal:
    alerts: set = field(default_factory=set)
    retried: set = field(default_factory=set)
    live: str = ""

    def check(self, revision, *, error=None, complete=True, fresh=True,
              fixtures=1, odds=1, picks=1, published=False):
        if error:
            reason = error if error in ("timeout", "429", "import_failed") else "technical"
        elif not complete:
            reason = "partial"
        elif not fresh:
            reason = "stale"
        elif any(type(n) is not int or n < 0 for n in (fixtures, odds, picks)):
            reason = "invalid"
        elif not fixtures:
            reason = "no_matches"
        elif not odds:
            reason = "missing_odds"
        elif not picks:
            reason = "no_eligible"
        elif not revision:
            reason = "invalid"
        elif published:
            self.live = revision
            return "verified", False, "none"
        else:
            reason = "publish_failed"
        notify = reason not in self.alerts
        self.alerts.add(reason)
        action = "wait_for_next_snapshot"
        if reason in ("no_matches", "no_eligible"):
            action = "daily_summary"
        elif reason == "publish_failed":
            action = "verify_readback"
            if revision not in self.retried and revision != self.live:
                self.retried.add(revision)
                action = "verify_then_replay_same_artifact_once_if_absent"
        return reason, notify, action
