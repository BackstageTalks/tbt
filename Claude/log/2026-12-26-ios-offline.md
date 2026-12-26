# iOS installation and offline navigation

Register the existing worker without requesting notification permission. Only top-level GET navigation failures outside /api receive static localized HTML. No Cache Storage writes. Safari hint dismissal stays local.

Local Chrome test (tests/browser_ios_offline.py) passed simulated iPhone UA, dismissal, standalone and browser exclusions, offline reload, retry, fresh server revision and empty caches. Node test_offline_push.cjs and test_offer_push_controls.cjs passed with mocked notifications. No device push or physical iPhone test.

Risk: first visit needs connectivity. Safari tabs cannot reliably detect a separate Home Screen installation. Roll back by restoring both JS files and allowing the prior worker to activate.
