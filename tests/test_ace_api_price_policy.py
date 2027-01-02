import copy
from datetime import datetime, timezone
import unittest
from scripts import ace_api_price_policy as policy
from scripts import pulse_sk_offer as sk

NOW=datetime(2027,1,2,8,tzinfo=timezone.utc)
CAPTURE='2027-01-02T07:30:00+00:00'
START='2027-01-02T09:00:00+00:00'


def ace(**updates):
    return dict(dict(market='aces',event_id='test-1',selection_id='p1',
                     player1={'id':'p1','name':'Alice Example'},player2={'id':'p2','name':'Beth Other'},
                     price_contract='player_total_ou',odds_contract_version='ace_df_real_api_v1',
                     odds_source='rapidapi',provider_id=1,captured_at=CAPTURE,scheduled_at=START,
                     price_status='priced_projection',odds=1.87,market_line=4.5,ou_side='over'), **updates)


def event(**updates):
    return dict(dict(book='tipsport',players=['Example Alice','Other Beth'],event_id='book-id',
                  captured_at=CAPTURE,scheduled_at=START,
                  lines=[dict(player=0,line=4.5,over=1.81,under=1.95,market_id='new-book-market')]),**updates)


class PolicyTests(unittest.TestCase):
    def test_default_off_original_path(self):
        self.assertFalse(policy.enabled({}))
        self.assertTrue(policy.enabled({'TBT_ACES_API_PRICE_ONLY':'true'}))
        r=[ace()]; ret=([{'market':'aces','odds':1.99}],{'priced':1})
        self.assertIs(policy.apply_sk_without_ace_replacement(lambda *a:ret,r,{},[],lambda _:r,NOW),ret)

    def test_verified_api_without_sk_retains_exact_quote(self):
        r=ace(); before=copy.deepcopy(r)
        out,audit=policy.filter_new_aces([r],[],NOW)
        self.assertEqual(out,[before]);self.assertIs(out[0],r)
        self.assertEqual(audit['api_qualified'],1)
        self.assertEqual(r,before)

    def test_propline_classical_book_only(self):
        good=ace(odds_source="propline",provider_id=2,odds_bookmaker="Pinnacle")
        bad=ace(odds_source="propline",provider_id=2,odds_bookmaker="PrizePicks")
        self.assertEqual(policy.filter_new_aces([good,bad],[],NOW)[0],[good])

    def test_synthetic_wrong_source_placeholder_and_time_rejected(self):
        bad=[ace(odds_source='blinq_statistical',provider_id=0),ace(odds=2.0),
             ace(odds_source='pulse_sk',provider_id=5),ace(price_contract='player_superiority'),
             ace(captured_at=START),ace(scheduled_at='2027-01-02T07:59:59+00:00'),
             ace(selection_id='wrong'),ace(odds=1.2)]
        out,audit=policy.filter_new_aces(bad,[],NOW)
        self.assertEqual(out,[]);self.assertEqual(audit['no_verified_api_price'],len(bad))

    def test_existing_issued_preserved_and_other_markets_unchanged(self):
        r=ace(odds_source='pulse_sk',provider_id=5);df={'market':'double_faults'}
        self.assertEqual(policy.filter_new_aces([r,df],['test-1'],NOW)[0],[r,df])

    def test_SK_cannot_reprice_or_introduce_aces_and_DF_unchanged(self):
        r,df=ace(),{'market':'double_faults','odds':1.7}
        def fake_apply(rows, links, predictions, select, now):
            self.assertEqual(rows,[df]);self.assertEqual(select([]),[df]);return [dict(df,odds=1.8)], {'priced':1}
        out,report=policy.apply_sk_without_ace_replacement(fake_apply,[r,df],{},[],lambda _:[ace(odds=1.5),df],NOW,confirmation_only=True)
        self.assertEqual(out,[r,dict(df,odds=1.8)]);self.assertTrue(report['aces_confirmation_only'])

    def test_same_market_dot_never_changes_API_line_or_price(self):
        r=ace(); before=copy.deepcopy(r)
        feed={'ace_picks':[r]}
        sk.mark_books(feed,{}, {'events':[event()]}, NOW,api_ace_confirmation_only=True)
        self.assertEqual(r.pop('sk_books'),['t']);self.assertEqual(r,before)

    def test_different_line_or_side_wrong_time_stale_no_confirmation(self):
        for e in [event(lines=[dict(player=0,line=5.5,over=1.81,under=1.95)]),
                  event(lines=[dict(player=0,line=4.5,under=1.95)]),
                  event(scheduled_at='2027-01-02T11:00:00+00:00'),
                  event(captured_at='2027-01-01T23:00:00+00:00')]:
            r=ace(); prior={'ace_picks':[dict(r,sk_books=['t'])]}
            sk.mark_books({'ace_picks':[r]},prior,{'events':[e]},NOW,api_ace_confirmation_only=True)
            self.assertEqual(r['sk_books'],[])


if __name__=='__main__':unittest.main()
