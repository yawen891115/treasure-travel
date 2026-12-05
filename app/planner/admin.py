from django.contrib import admin

from .models import PlaceFeedback, TripLog, UsageDay


@admin.register(TripLog)
class TripLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "session_key", "user_text")
    search_fields = ("user_text", "reply")


@admin.register(PlaceFeedback)
class PlaceFeedbackAdmin(admin.ModelAdmin):
    list_display = ("created_at", "place_name", "liked", "user")
    list_filter = ("liked",)


@admin.register(UsageDay)
class UsageDayAdmin(admin.ModelAdmin):
    list_display = ("day", "user", "requests", "micro_usd")
    date_hierarchy = "day"
