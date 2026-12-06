"""Web endpoints: the chat page, the chat API, feedback (thumbs up/down) and a health check."""

import json
import logging
from functools import lru_cache

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.db import connection
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET
from django.views.decorators.cache import never_cache
from django.http import HttpResponseBadRequest, HttpResponseNotFound, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from agent.agent import TripAgent
from agent.llm import ClaudeLLM
from agent.maps import make_maps
from agent.index import DEFAULT_CATALOG, Catalog
from agent.offline import OfflinePlanner
from agent.constraints import DAYS, hhmm_to_min, is_open, place_cost

from . import quota
from .limits import bounded_endpoint, has_paid_access, paid_mode
from .models import PlaceFeedback, TripLog

logger = logging.getLogger(__name__)
MAX_MESSAGE_LENGTH = 8000

MAX_HISTORY = 10  # remember the last 10 messages of the conversation


@lru_cache(maxsize=1)
def get_agent():
    """Build the agent once per server process."""
    index = Catalog()
    if settings.AGENT_BACKEND == "offline":
        return OfflinePlanner(index, make_maps(index))
    return TripAgent(ClaudeLLM(), index, make_maps(index), use_tools=True)


def _member(request):
    """The signed-in user, or None."""
    return request.user if request.user.is_authenticated else None


def _quota_left(request):
    """Plans the member can still make today; None when there is no daily cap to show."""
    user = _member(request)
    return quota.requests_left(user) if paid_mode() and user else None


def index(request):
    return render(
        request,
        "planner/index.html",
        {
            "backend": settings.AGENT_BACKEND,
            "paid_mode": paid_mode(),
            "maps_mode": settings.MAPS_MODE,
            "signup_enabled": settings.SIGNUP_ENABLED,
            "contact_email": settings.CONTACT_EMAIL,
            "quota_left": _quota_left(request),
        },
    )


@require_GET
def healthz(request):
    """Liveness only: no expensive model/API/data initialization."""
    return JsonResponse({"ok": True})


@require_GET
@never_cache
def readyz(request):
    """Readiness probes local artifacts, database and limiter cache. No paid API calls."""
    import uuid

    try:
        if settings.MAPS_MODE == "google":
            import os
            from pathlib import Path

            if not Path(os.environ.get("GOOGLE_PLACE_IDS_FILE", "")).is_file():
                raise RuntimeError("verified place ID mapping unavailable")
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM planner_triplog LIMIT 1")
        key = "readiness:" + uuid.uuid4().hex
        cache.set(key, "ok", 10)
        if cache.get(key) != "ok":
            raise RuntimeError("cache unavailable")
        cache.delete(key)
        if not (DEFAULT_CATALOG.is_file() and DEFAULT_CATALOG.stat().st_size):
            raise RuntimeError("place catalog unavailable")
    except Exception:
        return JsonResponse({"ready": False}, status=503)
    return JsonResponse({"ready": True})


def _data_source():
    live = settings.MAPS_MODE == "google"
    return {
        "backend": settings.AGENT_BACKEND,
        "maps_mode": settings.MAPS_MODE,
        "attribution": "Google Maps" if live else None,
        "attribution_url": "https://maps.google.com" if live else None,
        "curated_catalog": True,
        "cost_basis": "heuristic estimates",
        "travel_basis": "Google route-duration estimate" if live else "distance-based estimate",
        "history_persisted": not live,
    }


def session_payload(request):
    return {
        "authenticated": request.user.is_authenticated,
        "paid_access": has_paid_access(request.user),
        "signup_enabled": settings.SIGNUP_ENABLED,
        "quota_left": _quota_left(request),
        "csrf_token": get_token(request),
        "data_source": _data_source(),
    }


@require_GET
@never_cache
@ensure_csrf_cookie
def api_session(request):
    return JsonResponse(session_payload(request))


@require_POST
@never_cache
@bounded_endpoint("login")
def api_login(request):
    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError("invalid object")
        username, password = data.get("username"), data.get("password")
        if not isinstance(username, str) or not isinstance(password, str):
            raise ValueError("invalid credentials")
        if not username or len(username) > 150 or not password or len(password) > 1024:
            raise ValueError("invalid credentials")
    except (ValueError, TypeError):
        return JsonResponse({"error": "invalid_login_request"}, status=400)
    user = authenticate(request, username=username, password=password)
    if user is None:
        return JsonResponse({"error": "invalid_credentials"}, status=401)
    login(request, user)
    return JsonResponse(session_payload(request))


@require_POST
@never_cache
def api_logout(request):
    logout(request)
    return JsonResponse(session_payload(request))


class PlannerLoginView(LoginView):
    template_name = "registration/login.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(signup_enabled=settings.SIGNUP_ENABLED, **kwargs)

    @method_decorator(bounded_endpoint("login"))
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)


@require_GET
@ensure_csrf_cookie
def signup_page(request):
    if not settings.SIGNUP_ENABLED:
        return HttpResponseNotFound("Signup is closed.")
    return render(request, "registration/signup.html")


def _warnings(itinerary, prefs, idx):
    """Quick sanity checks we can do with what we know about the trip so far."""
    out = []
    day = str(prefs.get("day", "")).strip().lower()
    for stop in itinerary.get("stops", []):
        item = idx.by_id.get(stop["place_id"])
        if item is None or day not in DAYS:
            continue
        try:
            start, end = hhmm_to_min(stop["arrive"]), hhmm_to_min(stop["leave"])
        except ValueError:
            continue
        if is_open(idx.hours[item], DAYS.index(day), start, end) is False:
            out.append(
                f"{stop.get('name', 'A stop')} may be closed at {stop['arrive']} on {day.title()}."
            )
    return out


def _read_message(request):
    """The message in the JSON body, or None if the body is not {"message": "<1-8000 chars>"}."""
    try:
        data = json.loads(request.body)
        if not isinstance(data, dict) or not isinstance(data.get("message"), str):
            return None
        message = data["message"].strip()
    except (ValueError, TypeError):
        return None
    return message if message and len(message) <= MAX_MESSAGE_LENGTH else None


def _quota_error(user):
    """Reserve today's quota for a paid-mode request; an error response if there is none left."""
    try:
        quota.reserve(user)
    except quota.QuotaExceeded as exc:
        status = 429 if exc.code == "daily_limit_reached" else 503
        response = JsonResponse({"error": exc.code}, status=status)
        response["Retry-After"] = str(exc.retry_after)
        return response
    return None


TASTE_KEYS = ("liked_places", "disliked_places")


def _taste(request, user):
    """Place ids this visitor liked and disliked: their latest rating of each place."""
    own = PlaceFeedback.objects.filter(user=user) if user else None
    if own is None:
        own = PlaceFeedback.objects.filter(session_key=request.session.session_key)
    latest = {row.place_id: row.liked for row in own.order_by("created_at")}
    return (
        [place for place, liked in latest.items() if liked],
        [place for place, liked in latest.items() if not liked],
    )


def _run_planner(message, history, prefs, taste):
    agent = get_agent()
    liked, disliked = taste
    facts = {**prefs, "liked_places": liked, "disliked_places": disliked}
    candidates = (
        None
        if settings.AGENT_BACKEND == "offline"
        else agent.index.search(message, k=10, liked=liked, disliked=disliked) or None
    )
    result = agent.run(
        message, request=facts, history=history, preferences=prefs, candidates=candidates
    )
    # Ratings are read fresh from the database each turn, so they are not kept in the session.
    result["preferences"] = {k: v for k, v in result["preferences"].items() if k not in TASTE_KEYS}
    return agent, result


def _stops_payload(itinerary, index):
    """Each stop with the name, categories and estimated cost the page shows."""
    stops = []
    for stop in itinerary["stops"] if itinerary else []:
        row = index.places.iloc[index.by_id[stop["place_id"]]]
        stops.append(
            {
                **stop,
                "name": row["name"],
                "categories": row["categories"],
                "est_cost": place_cost(row),
            }
        )
    return stops


def _remember_turn(request, user, message, reply, result, history):
    """Keep a short text-only history for the next turn, and log the trip.

    With live Google data nothing is kept: provider-derived hours and routes must not enter
    sessions or logs, so the live endpoint is stateless and each message carries the full trip.
    """
    if settings.MAPS_MODE == "google":
        request.session.pop("history", None)
        request.session.pop("preferences", None)
        return
    itinerary = result["itinerary"]
    history_reply = reply
    if itinerary:
        history_reply += "\nPrevious itinerary: " + json.dumps(itinerary, ensure_ascii=False)
    turn = [{"role": "user", "content": message}, {"role": "assistant", "content": history_reply}]
    request.session["history"] = (history + turn)[-MAX_HISTORY:]
    request.session["preferences"] = result["preferences"]
    TripLog.objects.create(
        user=user,
        session_key=request.session.session_key,
        user_text=message,
        reply=reply,
        itinerary=itinerary,
        tool_calls=result["tool_calls"],
    )


@require_POST
@never_cache
@bounded_endpoint("chat", paid_access=True)
def api_chat(request):
    message = _read_message(request)
    if message is None:
        return HttpResponseBadRequest(
            f'send JSON like {{"message": "..."}} with 1 to {MAX_MESSAGE_LENGTH} characters'
        )
    user = _member(request)
    if paid_mode() and (error := _quota_error(user)):
        return error
    if not request.session.session_key:
        request.session.save()
    stateful = settings.MAPS_MODE != "google"
    history = request.session.get("history", []) if stateful else []
    prefs = request.session.get("preferences", {}) if stateful else {}

    try:
        agent, result = _run_planner(message, history, prefs, _taste(request, user))
    except Exception as exc:
        # Never send provider exceptions, credentials, or debug traces to the browser.
        logger.warning("Planner unavailable (%s)", type(exc).__name__)
        return JsonResponse(
            {"error": "Planner temporarily unavailable. Please try again."}, status=503
        )
    if paid_mode():
        quota.record_spend(user, result.get("usage", {}))
    itinerary = result["itinerary"]
    reply = result["reply"] or (
        "Here is a plan." if itinerary else "Could you tell me more about your trip?"
    )
    _remember_turn(request, user, message, reply, result, history)
    return JsonResponse(
        {
            "reply": reply,
            "stops": _stops_payload(itinerary, agent.index),
            "history_persisted": stateful,
            "quota_left": _quota_left(request),
            "data_source": _data_source(),
            "preferences": result["preferences"],
            "warnings": _warnings(itinerary, result["preferences"], agent.index)
            if itinerary
            else [],
        }
    )


@require_POST
@bounded_endpoint("feedback", paid_access=True)
def api_feedback(request):
    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError("expected an object")
        pid, name, liked = data.get("place_id"), data.get("place_name", ""), data.get("liked")
        if not isinstance(pid, str) or not pid.strip() or len(pid) > 128:
            raise ValueError("invalid place id")
        if not isinstance(name, str) or len(name) > 256 or type(liked) is not bool:
            raise ValueError("invalid feedback")
        if not request.session.session_key:
            request.session.save()
        PlaceFeedback.objects.create(
            user=_member(request),
            session_key=request.session.session_key,
            place_id=data["place_id"],
            place_name="" if settings.MAPS_MODE == "google" else data.get("place_name", ""),
            liked=liked,
        )
    except (ValueError, TypeError):
        return HttpResponseBadRequest("bad feedback")
    return JsonResponse({"saved": True})


@require_POST
def api_reset(request):
    request.session.pop("history", None)
    request.session.pop("preferences", None)
    return JsonResponse({"reset": True})
