"""Accounts: public signup, account deletion, and the privacy and terms pages."""

import json

from django.conf import settings
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .limits import bounded_endpoint
from .views import session_payload


def _string_fields(request, *names):
    """The named string fields of the JSON body, or None if the body is not shaped like that."""
    try:
        data = json.loads(request.body)
    except ValueError:
        return None
    if not isinstance(data, dict) or not all(isinstance(data.get(n), str) for n in names):
        return None
    return [data[n] for n in names]


@require_POST
@never_cache
@bounded_endpoint("login")
def api_signup(request):
    if not settings.SIGNUP_ENABLED:
        return JsonResponse({"error": "signup_closed"}, status=404)
    fields = _string_fields(request, "email", "password")
    if fields is None:
        return JsonResponse({"error": "invalid_signup_request"}, status=400)
    email, password = fields[0].strip().lower(), fields[1]
    try:
        if len(email) > 150 or len(password) > 1024:
            raise ValidationError("too long")
        validate_email(email)
    except ValidationError:
        return JsonResponse({"error": "invalid_email"}, status=400)
    User = get_user_model()
    try:
        validate_password(password, User(username=email, email=email))
    except ValidationError as exc:
        return JsonResponse({"error": "weak_password", "messages": exc.messages}, status=400)
    if User.objects.filter(username__iexact=email).exists():
        return JsonResponse({"error": "email_taken"}, status=409)
    try:
        user = User.objects.create_user(username=email, email=email, password=password)
    except IntegrityError:  # two signups for the same email at the same moment
        return JsonResponse({"error": "email_taken"}, status=409)
    login(request, user)
    return JsonResponse(session_payload(request), status=201)


@require_POST
@never_cache
@bounded_endpoint("login")
def api_delete_account(request):
    """Delete the signed-in member, with their trip logs, ratings and usage counters."""
    user = request.user
    if not user.is_authenticated:
        return JsonResponse({"error": "authentication_required"}, status=401)
    if user.is_staff:  # the operator's own accounts are removed in the admin, not by a stray click
        return JsonResponse({"error": "operator_account"}, status=403)
    fields = _string_fields(request, "password")
    if fields is None:
        return JsonResponse({"error": "invalid_request"}, status=400)
    if not user.check_password(fields[0]):
        return JsonResponse({"error": "wrong_password"}, status=403)
    logout(request)
    user.delete()
    return JsonResponse(session_payload(request))


def _legal(request, template):
    return render(
        request,
        template,
        {
            "operator": settings.OPERATOR_NAME or "the operator of this site",
            "contact_email": settings.CONTACT_EMAIL,
            "retention_days": settings.RETENTION_DAYS,
            "live_model": settings.AGENT_BACKEND == "claude",
            "live_maps": settings.MAPS_MODE == "google",
            "signup_enabled": settings.SIGNUP_ENABLED,
            "daily_limit": settings.PLANNER_DAILY_USER_LIMIT,
        },
    )


@require_GET
def privacy(request):
    return _legal(request, "planner/privacy.html")


@require_GET
def terms(request):
    return _legal(request, "planner/terms.html")
