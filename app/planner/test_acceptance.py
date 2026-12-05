"""Runs the acceptance script against a real local server, so the script itself stays honest."""

import sys
from pathlib import Path

from django.test import LiveServerTestCase, override_settings

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import acceptance  # noqa: E402


@override_settings(AGENT_BACKEND="offline", PLANNER_LIMITS_ENABLED=False)
class AcceptanceScriptTests(LiveServerTestCase):
    @override_settings(SIGNUP_ENABLED=True)
    def test_every_check_passes_and_the_throwaway_account_is_removed(self):
        from django.contrib.auth import get_user_model

        results = acceptance.run(self.live_server_url)
        failed = [(name, detail) for name, passed, detail in results if not passed]
        self.assertEqual(failed, [])
        names = [name for name, _, _ in results]
        self.assertIn("delete the throwaway account", names)
        self.assertEqual(get_user_model().objects.count(), 0)

    @override_settings(AGENT_BACKEND="claude", SIGNUP_ENABLED=False)
    def test_a_site_that_needs_sign_in_reports_the_missing_account(self):
        results = acceptance.run(self.live_server_url)
        self.assertEqual(results[-1][:2], ("an account to plan with", False))
