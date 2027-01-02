import copy
from datetime import datetime, timezone
import unittest

from scripts.model_decision_digest import build, render_text, TT_CHAMPION, TT_SHADOW

NOW = datetime(2027, 1, 2, 8, tzinfo=timezone.utc)
STAMP = NOW.isoformat()
METRIC = dict(accuracy=.7, log_loss=.55, brier_score=.19, ece_10=.03)


def ten():
    return dict(schema=1, source='private_github_releases_and_readiness_audit',
                updated_at=STAMP, source_generated_at=STAMP, shadow_generated_at=STAMP,
                stale=False, health_warnings=[], production_version='champ', candidate_version='chall',
                shadow_pair_state='current', candidate_active=True,
                shadow=dict(captured=210, settled=200, settled_utc_days=5,
                            minimum_for_review=200, minimum_days_for_review=3,
                            production=METRIC, candidate=dict(METRIC, accuracy=.73),
                            gate=dict(ready_for_promotion_review=True)))


def tt():
    return dict(review_after=100, rules={TT_CHAMPION: dict(n=100, wins=73, pending=0),
                                       TT_SHADOW: dict(n=110, wins=87, pending=1)})


def pair():
    metric = dict(n=120,accuracy=.6,brier=.23,logloss=.66)
    return dict(version='elite-v5-01',issued=130,review_after=100,
                paired=dict(v3=metric,v5=dict(metric,accuracy=.63,brier=.22,logloss=.64),market=metric),
                picks=dict(v3=dict(n=15),v5=dict(n=18)),passed=None)


def hb():
    return dict(offline_only=True, published=False, model_version='baseline-v1',
                eligible_matches=120, test_draws=5, accuracy_1x2=.64, log_loss_1x2=.7,
                brier_1x2=.4, goals_mae=5.1)


class DigestTests(unittest.TestCase):
    def test_three_existing_inputs(self):
        d = build(ten(), tt(), hb(), tt_observed_at=STAMP, hb_observed_at=STAMP, tt_paired=pair(), now=NOW)
        self.assertFalse(d['promotion_authorized'])
        a,b,c = d['sports']
        self.assertEqual(a['decision'], 'REVIEW')
        self.assertEqual(b['reason'], 'awaiting_existing_sample')
        self.assertEqual(b['settled_v5_picks'], 18)
        self.assertEqual(b['metrics']['production']['accuracy'], .6)
        self.assertEqual(b['top_selections']['v3_72']['wins'],73)
        self.assertIsNone(b['top_selections']['v5_72'])
        self.assertEqual(c['reason'], 'offline_baseline_only')
        self.assertIsNone(c['champion'])
        self.assertEqual(c['metrics']['offline_baseline']['sample'], 120)

    def test_compact_text_shows_three_sports_no_approval_command(self):
        d = build(ten(), tt(), hb(), tt_observed_at=STAMP, hb_observed_at=STAMP, tt_paired=pair(), now=NOW)
        lines = render_text(d).splitlines()
        self.assertEqual(len(lines), 4)
        self.assertIn("NA KONTROLU", lines[1])
        self.assertIn("120 párov", lines[2])
        self.assertIn("V5 72 % —", lines[2])
        self.assertIn("offline", lines[3])
        self.assertNotIn("NASADIŤ", render_text(d))

    def test_missing_sources_keep_not_zero(self):
        d = build(now=NOW)
        self.assertEqual([x['sport'] for x in d['sports']], ['TEN','TT','HB'])
        self.assertTrue(all(x['metrics'] is None and x['decision']=='KEEP' for x in d['sports']))

    def test_tennis_existing_sample_and_gate(self):
        r = ten(); r['shadow']['settled'] = 199
        self.assertEqual(build(r, now=NOW)['sports'][0]['reason'], 'awaiting_existing_sample')
        r['shadow']['settled']=200; r['shadow']['gate']['ready_for_promotion_review']=False
        self.assertEqual(build(r, now=NOW)['sports'][0]['reason'], 'existing_gate_not_met')

    def test_stale_awaiting_pair_and_invalid(self):
        r = ten(); r['shadow_generated_at']='2026-12-31T00:00:00+00:00'
        self.assertEqual(build(r, now=NOW)['sports'][0]['reason'], 'stale_or_unhealthy_evidence')
        r=ten(); r['shadow_pair_state']='awaiting_new_pair'
        self.assertIsNone(build(r, now=NOW)['sports'][0]['candidate'])
        r=ten(); r['shadow']['settled']=211
        self.assertEqual(build(r, now=NOW)['sports'][0]['reason'], 'invalid_evidence')

    def test_tt_requires_verified_time_and_existing_paired_gate(self):
        self.assertEqual(build(tt=tt(), now=NOW)['sports'][1]['reason'], 'stale_or_unverified_report_time')
        r=tt(); r['rules'][TT_CHAMPION]['wins']=101
        self.assertIsNone(build(tt=r, tt_observed_at=STAMP, now=NOW)['sports'][1]['top_selections'])
        r=tt(); r['rules'][TT_CHAMPION].update(n=0,wins=0)
        self.assertEqual(build(tt=r, tt_observed_at=STAMP,now=NOW)['sports'][1]['reason'], 'paired_evidence_missing')
        g=pair(); g['passed']=True
        self.assertEqual(build(tt_paired=g,tt_observed_at=STAMP,now=NOW)['sports'][1]['reason'], 'invalid_evidence')
        g['picks']['v5']['n']=100
        self.assertEqual(build(tt_paired=g,tt_observed_at=STAMP,now=NOW)['sports'][1]['decision'], 'REVIEW')
        g['paired']['v5']['n']=119
        self.assertEqual(build(tt_paired=g,tt_observed_at=STAMP,now=NOW)['sports'][1]['reason'], 'invalid_evidence')

    def test_tt_72_slice_is_subset_not_gate(self):
        start='2027-01-02T06:00:00+00:00'; observed='2027-01-02T06:30:00+00:00'
        picks={'a': dict(start=start,ids=['p1','p2'],probability=.73,side=0),
               'b': dict(start=start,ids=['p1','p2'],probability=.72,side=0),
               'c': dict(start=start,ids=['p1','p2'],probability=.71,side=0)}
        cards={'a':['a',start,None,None,3,1,None,'final','p1','p2',observed],
               'b':['b',start,None,None,3,1,None,'final','p2','p1',observed],
               'c':['c',start,None,None,3,1,None,'final','p1','p2',observed]}
        d=build(tt=tt(),tt_paired=pair(),tt_shadow=[dict(rule=TT_SHADOW,picks=picks)],
                tt_cards=cards,tt_observed_at=STAMP,now=NOW)['sports'][1]
        self.assertEqual(d['top_selections']['v5_72'],dict(settled=2,wins=1,pending=0))
        self.assertEqual(d['decision'],'KEEP')

    def test_hb_report_is_not_serving_model(self):
        r=hb(); r['published']=True
        self.assertEqual(build(hb=r,hb_observed_at=STAMP,now=NOW)['sports'][2]['reason'], 'unrecognized_evidence')
        r=hb(); r['accuracy_1x2']=float('nan')
        self.assertEqual(build(hb=r,hb_observed_at=STAMP,now=NOW)['sports'][2]['reason'], 'invalid_evidence')

    def test_bad_sport_does_not_hide_healthy_other_sport(self):
        r=copy.deepcopy(ten()); r['shadow']['production']['accuracy']=2
        d=build(r,tt(),hb(),tt_observed_at=STAMP,hb_observed_at=STAMP,tt_paired=pair(),now=NOW)
        self.assertEqual(d['sports'][0]['reason'],'invalid_evidence')
        self.assertEqual(d['sports'][1]['reason'],'awaiting_existing_sample')
        self.assertEqual(d['sports'][2]['reason'],'offline_baseline_only')


if __name__=='__main__':
    unittest.main()
