"""Operational invariants for optional capture without duplicate paid refreshes."""
from pathlib import Path
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def workflow(name):
    return yaml.safe_load((ROOT / '.github/workflows' / name).read_text())


class FortunaWorkflow(unittest.TestCase):
    def test_single_reusable_capture_and_no_duplicate_external_clock(self):
        child = workflow('fortuna-aces.yml')
        triggers = child.get('on', child.get(True))
        self.assertIn('workflow_call', triggers)
        self.assertIn('scripts/fortuna_aces_bounds.py', triggers['push']['paths'])
        self.assertNotIn('schedule', triggers)
        self.assertNotIn('repository_dispatch', triggers)
        evening = workflow('propline-evening-odds.yml')
        self.assertEqual(evening['jobs']['fortuna']['uses'], './.github/workflows/fortuna-aces.yml')
        self.assertTrue(evening['jobs']['fortuna']['with']['optional'])

    def test_optional_failure_cannot_break_parent_daily_success_guard(self):
        child = workflow('fortuna-aces.yml')
        self.assertEqual(child['jobs']['capture']['continue-on-error'], '${{ inputs.optional || false }}')
        morning = workflow('morning-refresh.yml')
        self.assertTrue(morning['jobs']['fortuna']['with']['optional'])
        self.assertEqual(morning['jobs']['fortuna']['with']['target_window'], 'today')
        self.assertEqual(morning['jobs']['dispatch']['needs'], 'fortuna')
        self.assertIn('always()', morning['jobs']['dispatch']['if'])
        source = (ROOT / '.github/workflows/morning-refresh.yml').read_text()
        self.assertIn('run.get("conclusion") == "success"', source)

    def test_workflow_uses_the_cli_detail_cap_and_extends_next_day_only(self):
        steps = workflow('fortuna-aces.yml')['jobs']['capture']['steps']
        run = next(s['run'] for s in steps if s.get('id') == 'capture')
        self.assertNotIn('--max-events', run)
        self.assertIn("""if [[ "${ALLOW_SAME_DAY,,}" == 'true' || "$TARGET_WINDOW" == 'today' ]]; then""", run)
        self.assertIn('args+=(--allow-same-day)\nelse\n  args+=(--max-seconds 600)', run)

    def test_source_failure_is_archived_before_it_is_reported(self):
        child = workflow('fortuna-aces.yml')
        steps = child['jobs']['capture']['steps']
        capture = next(i for i, s in enumerate(steps) if s.get('id') == 'capture')
        archive = next(i for i, s in enumerate(steps) if 'python scripts/archive_fortuna_aces.py' in s.get('run', ''))
        failure = next(i for i, s in enumerate(steps) if 'exit 1' in s.get('run', ''))
        self.assertTrue(steps[capture]['continue-on-error'])
        self.assertLess(capture, archive)
        self.assertLess(archive, failure)
        self.assertIn("steps.capture.outcome != 'skipped'", steps[archive]['if'])
        self.assertFalse(any(step.get('uses', '').startswith('actions/upload-artifact@') for step in steps))
        self.assertEqual(child['jobs']['capture']['timeout-minutes'],
                         "${{ inputs.target_window != 'today' && !inputs.allow_same_day && 14 || 8 }}")
        self.assertNotIn('stage_aces_offer_cdb', str(child))


if __name__ == '__main__':
    unittest.main()
