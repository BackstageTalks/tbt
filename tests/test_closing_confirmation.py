from unittest.mock import Mock, call

import pytest
import closing_receipts as cr


def test_recheck_before_planning(monkeypatch, tmp_path):
    summary = tmp_path / "summary"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    monkeypatch.setenv("GITHUB_REPOSITORY", "BackstageTalks/tbt")
    sleep = Mock()
    monkeypatch.setattr(cr.time, "sleep", sleep)
    read = Mock(side_effect=[cr.UnconfirmedOffer(), []])
    monkeypatch.setattr(cr, "confirmed_offer", read)
    assert cr.wait_for_offer() == []
    sleep.assert_called_once_with(60)
    assert not summary.exists()
    read.side_effect = cr.UnconfirmedOffer()
    sleep.reset_mock()
    plan = Mock()
    monkeypatch.setattr(cr, "plan", plan)
    cr.main()
    plan.assert_not_called()
    assert sleep.call_args_list == [call(60)] * 4
    assert "still unconfirmed" in summary.read_text()


@pytest.mark.parametrize("reason", ["Private offer digest mismatch", "Offer generation mismatch"])
def test_integrity_errors_propagate(monkeypatch, reason):
    read = Mock(side_effect=ValueError(reason))
    monkeypatch.setattr(cr, "confirmed_offer", read)
    with pytest.raises(ValueError, match=reason):
        cr.wait_for_offer()
    read.assert_called_once()


def test_publication_swap_is_awaited_but_a_stuck_one_fails(monkeypatch):
    from issued_replay_aggregate import UnresolvedTransaction
    sleep = Mock()
    monkeypatch.setattr(cr.time, "sleep", sleep)
    read = Mock(side_effect=[UnresolvedTransaction(), UnresolvedTransaction(), ["offer"]])
    monkeypatch.setattr(cr, "confirmed_offer", read)
    assert cr.wait_for_offer() == ["offer"]
    assert sleep.call_args_list == [call(60)] * 2
    read.side_effect = UnresolvedTransaction("stuck")
    with pytest.raises(UnresolvedTransaction):
        cr.wait_for_offer()
