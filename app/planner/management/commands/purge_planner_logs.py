"""Operator-controlled retention; dry-run unless --apply is explicitly supplied."""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from planner.models import PlaceFeedback, TripLog, UsageDay

USAGE_DAYS = 90  # daily counters hold no text; keep a quarter for cost review


class Command(BaseCommand):
    help = "Preview or delete trip logs, ratings and old usage counters (default: dry-run)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=settings.RETENTION_DAYS,
            help="age limit for logs and ratings (default: RETENTION_DAYS)",
        )
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        if options["days"] < 1:
            raise CommandError("--days must be at least 1")
        now = timezone.now()
        targets = [
            (
                TripLog.objects.filter(created_at__lt=now - timedelta(days=options["days"])),
                "TripLog",
            ),
            (
                PlaceFeedback.objects.filter(created_at__lt=now - timedelta(days=options["days"])),
                "PlaceFeedback",
            ),
            (
                UsageDay.objects.filter(day__lt=timezone.localdate() - timedelta(days=USAGE_DAYS)),
                "UsageDay",
            ),
        ]
        for records, name in targets:
            count = records.count()
            if options["apply"]:
                records.delete()
            verb = "Deleted" if options["apply"] else "Would delete"
            self.stdout.write(f"{verb} {count} {name} records")
