"""Check a running Treasure Travel site from the outside, the way a visitor would use it.

    python app/scripts/acceptance.py https://your-site.onrender.com
    python app/scripts/acceptance.py https://your-site.onrender.com --account NAME --password PW

Without --account it signs up a throwaway member when signup is open, uses it, and deletes
it (which also checks account deletion). A site that needs sign-in and has signup closed
needs --account. Exit code 0 means every check passed.
"""

import argparse
import secrets
import sys

import requests

MESSAGE = (
    "Saturday 10:00-18:00, 2 people, budget $120, walking, max 20 minutes, "
    "origin (42.3601, -71.0589), interests: art and coffee."
)


class Site:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.http = requests.Session()
        self.csrf = ""

    def get(self, path):
        return self.http.get(self.base + path, timeout=60)

    def post(self, path, body=None):
        headers = {"X-CSRFToken": self.csrf, "Referer": self.base + "/"}
        response = self.http.post(self.base + path, json=body or {}, headers=headers, timeout=180)
        if response.headers.get("content-type", "").startswith("application/json"):
            self.csrf = response.json().get("csrf_token", self.csrf)  # signing in rotates it
        return response

    def session(self):
        state = self.get("/api/session").json()
        self.csrf = state["csrf_token"]
        return state


def run(base, account=None, password=None):
    """Returns a list of (check name, passed, detail)."""
    site, results = Site(base), []

    def check(name, passed, detail=""):
        results.append((name, bool(passed), detail))
        return bool(passed)

    health = site.get("/healthz")
    check("liveness /healthz", health.status_code == 200, f"HTTP {health.status_code}")
    ready = site.get("/readyz")
    check("readiness /readyz (database, cache, catalog)", ready.status_code == 200, ready.text[:80])
    for path in ("/", "/privacy", "/terms"):
        page = site.get(path)
        check(f"page {path}", page.status_code == 200 and "Treasure Travel" in page.text)

    state = site.session()
    live = state["data_source"]["backend"] != "offline"
    throwaway = None
    if account:
        login = site.post("/api/login", {"username": account, "password": password})
        check("sign in", login.status_code == 200, f"HTTP {login.status_code}")
    elif state["signup_enabled"]:
        throwaway = f"acceptance-{secrets.token_hex(4)}@example.com"
        password = secrets.token_urlsafe(18)
        signup = site.post("/api/signup", {"email": throwaway, "password": password})
        check("sign up a throwaway member", signup.status_code == 201, f"HTTP {signup.status_code}")
    elif live:
        check("an account to plan with", False, "signup is closed: pass --account and --password")
        return results

    chat = site.post("/api/chat", {"message": MESSAGE})
    body = (
        chat.json() if chat.headers.get("content-type", "").startswith("application/json") else {}
    )
    stops = body.get("stops", [])
    check(
        "plan a trip",
        chat.status_code == 200 and stops,
        f"HTTP {chat.status_code}, {len(stops)} stops",
    )
    if stops:
        check(
            "every stop has times and a name",
            all(s.get("arrive") and s.get("leave") and s.get("name") for s in stops),
        )
        rating = site.post(
            "/api/feedback",
            {"place_id": stops[0]["place_id"], "place_name": stops[0]["name"], "liked": True},
        )
        check("save a rating", rating.status_code == 200, f"HTTP {rating.status_code}")
    reset = site.post("/api/reset")
    check("start a new trip", reset.status_code == 200)

    if throwaway:
        gone = site.post("/api/account/delete", {"password": password})
        check(
            "delete the throwaway account",
            gone.status_code == 200 and not gone.json()["authenticated"],
        )
        site.session()
        again = site.post("/api/login", {"username": throwaway, "password": password})
        check("deleted account can no longer sign in", again.status_code == 401)
    elif account:
        out = site.post("/api/logout")
        check("sign out", out.status_code == 200 and not out.json()["authenticated"])
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("url", help="site address, e.g. https://your-site.onrender.com")
    parser.add_argument("--account", help="an existing username to sign in with")
    parser.add_argument("--password", help="its password")
    args = parser.parse_args(argv)
    if bool(args.account) != bool(args.password):
        parser.error("--account and --password go together")
    results = run(args.url, args.account, args.password)
    for name, passed, detail in results:
        print(
            f"{'PASS' if passed else 'FAIL'}  {name}"
            + (f"  ({detail})" if detail and not passed else "")
        )
    failed = sum(not passed for _, passed, _ in results)
    print(f"\n{len(results) - failed} of {len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
