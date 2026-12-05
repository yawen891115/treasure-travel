"""Daily limits for the paid planner: requests per member and total model spend.

Both limits are soft: requests already in flight can push a day slightly past the cap.
Spend counts model tokens only. Google Maps costs are capped in the Google Cloud console.
A request that fails still counts, so retrying cannot be used to get around the limit.
"""

from datetime import timedelta

from django.conf import settings
from django.db.models import F
from django.utils import timezone

from .models import UsageDay


class QuotaExceeded(Exception):
    def __init__(self, code, retry_after):
        super().__init__(code)
        self.code, self.retry_after = code, retry_after


def seconds_until_reset():
    now = timezone.localtime()
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((midnight - now).total_seconds()) + 1


def _today(**filters):
    return UsageDay.objects.filter(day=timezone.localdate(), **filters)


def _add(user, requests=0, micro_usd=0):
    row, _ = UsageDay.objects.get_or_create(day=timezone.localdate(), user=user)
    UsageDay.objects.filter(pk=row.pk).update(
        requests=F("requests") + requests, micro_usd=F("micro_usd") + micro_usd
    )


def requests_left(user):
    """How many planning requests this member has left today; None when there is no cap."""
    if user is None or user.is_staff:
        return None
    used = _today(user=user).values_list("requests", flat=True).first() or 0
    return max(settings.PLANNER_DAILY_USER_LIMIT - used, 0)


def reserve(user):
    """Count one request against today's limits, or raise QuotaExceeded. Call before planning."""
    spent = _today(user__isnull=True).values_list("micro_usd", flat=True).first() or 0
    if spent >= settings.PLANNER_DAILY_BUDGET_USD * 1_000_000:
        raise QuotaExceeded("daily_budget_reached", seconds_until_reset())
    if requests_left(user) == 0:
        raise QuotaExceeded("daily_limit_reached", seconds_until_reset())
    _add(None, requests=1)
    if user is not None:
        _add(user, requests=1)


def record_spend(user, usage):
    """Add the model tokens a finished request used to today's totals."""
    micro = round(
        usage.get("input_tokens", 0) * settings.LLM_PRICE_IN_PER_MTOK
        + usage.get("output_tokens", 0) * settings.LLM_PRICE_OUT_PER_MTOK
    )  # tokens x (USD per million tokens) = millionths of a dollar
    if micro:
        _add(None, micro_usd=micro)
        if user is not None:
            _add(user, micro_usd=micro)
