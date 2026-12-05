"""What we store: planning turns and ratings (purged after RETENTION_DAYS), daily usage counters."""

from django.conf import settings
from django.db import models
from django.db.models import Q


class TripLog(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE
    )  # deleting an account deletes its logs; null for visitors who never signed in
    session_key = models.CharField(max_length=64, db_index=True)
    user_text = models.TextField()
    reply = models.TextField(blank=True)
    itinerary = models.JSONField(null=True, blank=True)
    tool_calls = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class PlaceFeedback(models.Model):
    """In-app ratings: a traveler liked (or disliked) a suggested place."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE
    )
    session_key = models.CharField(max_length=64, db_index=True)
    place_id = models.CharField(max_length=128)
    place_name = models.CharField(max_length=256, blank=True)
    liked = models.BooleanField()
    created_at = models.DateTimeField(auto_now_add=True)


class UsageDay(models.Model):
    """Planning requests and model spend for one day.

    One row per signed-in user, plus one site-wide row (user is null) that the spending cap reads.
    """

    day = models.DateField()
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.CASCADE)
    requests = models.PositiveIntegerField(default=0)
    micro_usd = models.PositiveBigIntegerField(default=0)  # millionths of a US dollar

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["day", "user"],
                condition=Q(user__isnull=False),
                name="usage_one_row_per_user_day",
            ),
            models.UniqueConstraint(
                fields=["day"], condition=Q(user__isnull=True), name="usage_one_site_row_per_day"
            ),
        ]
