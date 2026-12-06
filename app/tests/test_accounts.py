"""Public signup, daily limits, account deletion, legal pages and production settings checks."""

import json
import os
import subprocess
import sys
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from planner import quota
from planner.models import PlaceFeedback, TripLog, UsageDay

User = get_user_model()
GOOD_PASSWORD = "a-long-test-password-1"
APP_DIR = Path(__file__).resolve().parents[1]


def post(client, url, body):
    return client.post(url, json.dumps(body), content_type="application/json")


@override_settings(PLANNER_LIMITS_ENABLED=False)
class SignupTests(TestCase):
    def test_signup_is_closed_by_default(self):
        self.assertEqual(post(self.client, "/api/signup", {}).status_code, 404)
        self.assertEqual(self.client.get("/accounts/signup/").status_code, 404)
        self.assertFalse(self.client.get("/api/session").json()["signup_enabled"])

    @override_settings(SIGNUP_ENABLED=True)
    def test_signup_creates_a_member_and_signs_them_in(self):
        self.assertEqual(self.client.get("/accounts/signup/").status_code, 200)
        response = post(
            self.client, "/api/signup", {"email": " Ann@Example.com ", "password": GOOD_PASSWORD}
        )
        self.assertEqual(response.status_code, 201)
        user = User.objects.get()
        self.assertEqual((user.username, user.email), ("ann@example.com", "ann@example.com"))
        self.assertNotEqual(user.password, GOOD_PASSWORD)  # stored as a hash
        self.assertFalse(user.is_staff)
        state = response.json()
        self.assertTrue(state["authenticated"] and state["paid_access"])

    @override_settings(SIGNUP_ENABLED=True)
    def test_signup_rejects_bad_input(self):
        cases = [
            ({"email": "not-an-email", "password": GOOD_PASSWORD}, 400, "invalid_email"),
            ({"email": "a@example.com", "password": "short"}, 400, "weak_password"),
            ({"email": "a@example.com", "password": "123456789012"}, 400, "weak_password"),
            ({"email": "a@example.com", "password": "password1234"}, 400, "weak_password"),
            (
                {"email": "a" * 150 + "@example.com", "password": GOOD_PASSWORD},
                400,
                "invalid_email",
            ),
            ({"email": "a@example.com"}, 400, "invalid_signup_request"),
            ({"email": 1, "password": GOOD_PASSWORD}, 400, "invalid_signup_request"),
        ]
        for body, status, error in cases:
            with self.subTest(body=body):
                response = post(self.client, "/api/signup", body)
                self.assertEqual((response.status_code, response.json()["error"]), (status, error))
        self.assertEqual(
            self.client.post("/api/signup", "{", content_type="text/plain").status_code, 400
        )
        self.assertEqual(User.objects.count(), 0)

    @override_settings(SIGNUP_ENABLED=True)
    def test_duplicate_email_is_refused_ignoring_case(self):
        User.objects.create_user("ann@example.com", "ann@example.com", GOOD_PASSWORD)
        response = post(
            self.client, "/api/signup", {"email": "ANN@example.com", "password": GOOD_PASSWORD}
        )
        self.assertEqual((response.status_code, response.json()["error"]), (409, "email_taken"))

    @override_settings(SIGNUP_ENABLED=True)
    def test_signup_needs_the_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        body = {"email": "ann@example.com", "password": GOOD_PASSWORD}
        self.assertEqual(post(client, "/api/signup", body).status_code, 403)
        token = client.get("/api/session").json()["csrf_token"]
        response = client.post(
            "/api/signup", json.dumps(body), content_type="application/json", HTTP_X_CSRFTOKEN=token
        )
        self.assertEqual(response.status_code, 201)

    @override_settings(
        SIGNUP_ENABLED=True, PLANNER_LIMITS_ENABLED=True, PLANNER_LOGIN_RATE=2, REDIS_URL=""
    )
    def test_signup_attempts_share_the_login_rate_limit(self):
        statuses = [post(self.client, "/api/signup", {"email": "x"}).status_code for _ in range(3)]
        self.assertEqual(statuses, [400, 400, 429])


def fake_agent(input_tokens=1000, output_tokens=500):
    agent = MagicMock()
    agent.index.search.return_value = []
    agent.run.return_value = {
        "itinerary": None,
        "reply": "ok",
        "preferences": {},
        "tool_calls": [],
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
    }
    return agent


def chat(client):
    return post(client, "/api/chat", {"message": "a day in Boston"})


@override_settings(
    AGENT_BACKEND="claude",
    MAPS_MODE="offline",
    PLANNER_LIMITS_ENABLED=False,
    SIGNUP_ENABLED=True,
    PLANNER_DAILY_USER_LIMIT=2,
    PLANNER_DAILY_BUDGET_USD=1,
    LLM_PRICE_IN_PER_MTOK=3.0,
    LLM_PRICE_OUT_PER_MTOK=15.0,
)
class QuotaTests(TestCase):
    def setUp(self):
        self.member = User.objects.create_user("m@example.com", password=GOOD_PASSWORD)
        self.other = User.objects.create_user("o@example.com", password=GOOD_PASSWORD)
        self.staff = User.objects.create_user("owner", password=GOOD_PASSWORD, is_staff=True)
        patcher = patch("planner.views.get_agent", return_value=fake_agent())
        self.agent = patcher.start()
        self.addCleanup(patcher.stop)

    def test_member_can_plan_until_the_daily_limit(self):
        self.client.force_login(self.member)
        first = chat(self.client)
        self.assertEqual((first.status_code, first.json()["quota_left"]), (200, 1))
        self.assertEqual(chat(self.client).json()["quota_left"], 0)
        blocked = chat(self.client)
        self.assertEqual(
            (blocked.status_code, blocked.json()["error"]), (429, "daily_limit_reached")
        )
        self.assertGreater(int(blocked["Retry-After"]), 0)
        self.assertEqual(self.agent.return_value.run.call_count, 2)  # the blocked one never ran

    def test_limit_is_per_member_and_staff_are_exempt(self):
        self.client.force_login(self.member)
        for _ in range(2):
            chat(self.client)
        other = Client()
        other.force_login(self.other)
        self.assertEqual(chat(other).status_code, 200)
        owner = Client()
        owner.force_login(self.staff)
        self.assertTrue(all(chat(owner).status_code == 200 for _ in range(4)))

    def test_limit_resets_the_next_day(self):
        self.client.force_login(self.member)
        for _ in range(2):
            chat(self.client)
        self.assertEqual(chat(self.client).status_code, 429)
        tomorrow = timezone.localdate() + timedelta(days=1)
        with patch("planner.quota.timezone.localdate", return_value=tomorrow):
            self.assertEqual(chat(self.client).status_code, 200)

    def test_failed_requests_still_count(self):
        self.agent.return_value.run.side_effect = RuntimeError("provider down")
        self.client.force_login(self.member)
        self.assertEqual([chat(self.client).status_code for _ in range(3)], [503, 503, 429])

    def test_spend_is_tokens_times_price(self):
        self.client.force_login(self.member)
        chat(self.client)
        site = UsageDay.objects.get(user=None)
        self.assertEqual(site.micro_usd, 1000 * 3 + 500 * 15)  # $0.0105
        self.assertEqual(site.requests, 1)
        self.assertEqual(UsageDay.objects.get(user=self.member).micro_usd, 10_500)

    def test_site_budget_stops_everyone_including_staff(self):
        self.agent.return_value.run.return_value["usage"] = {
            "input_tokens": 200_000,
            "output_tokens": 30_000,
        }  # 200k x $3 + 30k x $15 per million = $1.05, past the $1 cap
        self.client.force_login(self.member)
        self.assertEqual(chat(self.client).status_code, 200)
        owner = Client()
        owner.force_login(self.staff)
        for client in (self.client, owner):
            response = chat(client)
            self.assertEqual(
                (response.status_code, response.json()["error"]), (503, "daily_budget_reached")
            )
        with patch(
            "planner.quota.timezone.localdate", return_value=date.today() + timedelta(days=1)
        ):
            self.assertEqual(chat(owner).status_code, 200)

    def test_logs_are_linked_to_the_member(self):
        self.client.force_login(self.member)
        chat(self.client)
        post(self.client, "/api/feedback", {"place_id": "p", "place_name": "P", "liked": True})
        self.assertEqual(TripLog.objects.get().user, self.member)
        self.assertEqual(PlaceFeedback.objects.get().user, self.member)

    def test_invalid_requests_do_not_use_the_quota(self):
        self.client.force_login(self.member)
        self.client.post("/api/chat", "nope", content_type="application/json")
        self.assertEqual(quota.requests_left(self.member), 2)

    @override_settings(AGENT_BACKEND="offline")
    def test_free_offline_planner_has_no_daily_quota(self):
        for _ in range(4):
            self.assertEqual(chat(self.client).status_code, 200)
        self.assertEqual(UsageDay.objects.count(), 0)


@override_settings(PLANNER_LIMITS_ENABLED=False, SIGNUP_ENABLED=True)
class DeleteAccountTests(TestCase):
    def setUp(self):
        self.member = User.objects.create_user("m@example.com", password=GOOD_PASSWORD)
        self.other = User.objects.create_user("o@example.com", password=GOOD_PASSWORD)
        for user in (self.member, self.other):
            TripLog.objects.create(user=user, session_key="s", user_text="trip")
            PlaceFeedback.objects.create(user=user, session_key="s", place_id="p", liked=True)
            UsageDay.objects.create(day=date.today(), user=user, requests=1)
        TripLog.objects.create(session_key="visitor", user_text="anonymous")

    def delete(self, password=GOOD_PASSWORD):
        return post(self.client, "/api/account/delete", {"password": password})

    def test_requires_sign_in_and_the_right_password(self):
        self.assertEqual(self.delete().status_code, 401)
        self.client.force_login(self.member)
        self.assertEqual(self.delete("wrong").status_code, 403)
        self.assertEqual(post(self.client, "/api/account/delete", {}).status_code, 400)
        self.assertTrue(User.objects.filter(pk=self.member.pk).exists())

    def test_deletes_the_member_and_only_their_data(self):
        self.client.force_login(self.member)
        response = self.delete()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["authenticated"])
        self.assertFalse(User.objects.filter(pk=self.member.pk).exists())
        self.assertEqual(TripLog.objects.filter(user=self.member).count(), 0)
        self.assertEqual(PlaceFeedback.objects.filter(user=self.member).count(), 0)
        self.assertEqual(UsageDay.objects.filter(user=self.member).count(), 0)
        self.assertEqual(TripLog.objects.count(), 2)  # the other member's and the visitor's
        self.assertEqual(UsageDay.objects.count(), 1)
        self.assertFalse(self.client.get("/api/session").json()["authenticated"])

    def test_staff_accounts_cannot_be_deleted_this_way(self):
        staff = User.objects.create_user("owner", password=GOOD_PASSWORD, is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.delete().status_code, 403)
        self.assertTrue(User.objects.filter(pk=staff.pk).exists())


@override_settings(OPERATOR_NAME="Example Co", CONTACT_EMAIL="help@example.com", RETENTION_DAYS=14)
class LegalPageTests(TestCase):
    def test_privacy_page_states_what_the_app_does(self):
        text = self.client.get("/privacy").content.decode()
        for expected in ("Example Co", "help@example.com", "14 days"):
            self.assertIn(expected, text)
        self.assertNotIn("Anthropic", text)  # offline planner: nothing leaves the server
        self.assertNotIn("salted hash", text)  # signup is closed, so no accounts to describe

    @override_settings(AGENT_BACKEND="claude", MAPS_MODE="google", SIGNUP_ENABLED=True)
    def test_privacy_page_names_providers_only_when_they_are_on(self):
        text = self.client.get("/privacy").content.decode()
        self.assertIn("Anthropic", text)
        self.assertIn("Google Maps", text)
        self.assertIn("salted hash", text)

    def test_terms_page_and_footer_links(self):
        self.assertContains(self.client.get("/terms"), "Example Co")
        home = self.client.get("/")
        self.assertContains(home, 'href="/privacy"')
        self.assertContains(home, 'href="/terms"')
        self.assertContains(home, "help@example.com")


class RetentionTests(TestCase):
    def test_usage_rows_are_kept_for_90_days(self):
        today = date.today()
        UsageDay.objects.create(day=today - timedelta(days=100), user=None)
        UsageDay.objects.create(day=today - timedelta(days=10), user=None)
        out = StringIO()
        call_command("purge_planner_logs", stdout=out)
        self.assertIn("Would delete 1 UsageDay", out.getvalue())
        call_command("purge_planner_logs", "--apply", stdout=StringIO())
        self.assertEqual(UsageDay.objects.get().day, today - timedelta(days=10))

    @override_settings(RETENTION_DAYS=7)
    def test_default_age_limit_follows_the_setting(self):
        from planner.management.commands.purge_planner_logs import Command

        old = TripLog.objects.create(session_key="s", user_text="old")
        TripLog.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=8))
        TripLog.objects.create(session_key="s", user_text="new")
        call_command(Command(), "--apply", stdout=StringIO())
        self.assertEqual(TripLog.objects.get().user_text, "new")


class ProductionSettingsTests(SimpleTestCase):
    """Production must refuse to start with unsafe or incomplete commercial settings."""

    BASE = {
        "DJANGO_DEBUG": "0",
        "DJANGO_SECRET_KEY": "k" * 20 + "".join(chr(65 + i) for i in range(26)) + "0123456789",
        "ALLOWED_HOSTS": "example.com",
        "REDIS_URL": "redis://localhost:6379",
        "AGENT_BACKEND": "offline",
    }

    SETUP = (
        "import django, os; "
        "os.environ['DJANGO_SETTINGS_MODULE']='travel_site.settings'; django.setup()"
    )

    def run_python(self, code, **extra):
        env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
        env.update(self.BASE, **extra)
        return subprocess.run(
            [sys.executable, "-c", code], cwd=APP_DIR, env=env, capture_output=True, text=True
        )

    def load(self, **extra):
        return self.run_python(self.SETUP, **extra)

    def test_a_complete_offline_configuration_starts(self):
        result = self.load()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_secret_key_must_be_long_and_random_looking(self):
        generated = "Zx3k9Qm2vB7nLp4RtY8wC1dF6hJ0sA5uEgIoKaMbNcO="  # 44 base64 characters
        self.assertEqual(self.load(DJANGO_SECRET_KEY=generated).returncode, 0)
        for key in (generated[:31], "dev-only-change-me", "a" * 40):
            with self.subTest(key=key[:8]):
                result = self.load(DJANGO_SECRET_KEY=key)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("DJANGO_SECRET_KEY", result.stderr)

    def test_signup_needs_operator_details(self):
        result = self.load(SIGNUP_ENABLED="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("OPERATOR_NAME", result.stderr)
        ok = self.load(
            SIGNUP_ENABLED="1", OPERATOR_NAME="Example Co", CONTACT_EMAIL="a@example.com"
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)

    def test_live_model_needs_prices_so_the_budget_can_be_enforced(self):
        live = {"AGENT_BACKEND": "claude", "ANTHROPIC_API_KEY": "k", "LLM_MODEL": "m"}
        result = self.load(**live)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("PRICE_IN_PER_MTOK", result.stderr)
        ok = self.load(**live, PRICE_IN_PER_MTOK="1", PRICE_OUT_PER_MTOK="5")
        self.assertEqual(ok.returncode, 0, ok.stderr)

    def test_render_hostname_is_trusted(self):
        code = (
            self.SETUP
            + "; from django.conf import settings as s"
            + "; print(s.ALLOWED_HOSTS, s.CSRF_TRUSTED_ORIGINS)"
        )
        out = self.run_python(code, RENDER_EXTERNAL_HOSTNAME="tt.onrender.com")
        self.assertIn("tt.onrender.com", out.stdout)
        self.assertIn("https://tt.onrender.com", out.stdout)

    def test_database_url_selects_postgres(self):
        code = (
            self.SETUP
            + "; from django.conf import settings as s; print(s.DATABASES['default']['ENGINE'])"
        )
        out = self.run_python(code, DATABASE_URL="postgres://u:p@localhost:5432/tt")
        self.assertIn("postgresql", out.stdout, out.stderr)
