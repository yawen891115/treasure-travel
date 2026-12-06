"""Write the site's likes and dislikes as a CSV for training the taste model.

    python app/manage.py export_interactions --out interactions.csv

Each visitor appears only as a keyed hash, never as an id, email or session key. A visitor's
latest rating of a place is exported as 5 (liked) or 1 (disliked). Ratings older than
RETENTION_DAYS are already purged, so a model trained on this export covers recent visitors.
"""

import csv
import hashlib

from django.conf import settings
from django.core.management.base import BaseCommand

from planner.models import PlaceFeedback


def visitor_hash(user_id, session_key):
    who = f"user:{user_id}" if user_id else f"session:{session_key}"
    return hashlib.sha256(f"{settings.SECRET_KEY}|{who}".encode()).hexdigest()[:16]


def latest_ratings():
    """{(visitor, place_id): liked} using each visitor's most recent rating of each place."""
    ratings = {}
    for row in PlaceFeedback.objects.order_by("created_at"):
        ratings[(visitor_hash(row.user_id, row.session_key), row.place_id)] = row.liked
    return ratings


class Command(BaseCommand):
    help = "Export likes and dislikes (visitors pseudonymised) for training the ALS taste model."

    def add_arguments(self, parser):
        parser.add_argument("--out", help="CSV file to write (default: standard output)")

    def handle(self, *args, **options):
        ratings = latest_ratings()
        out = open(options["out"], "w", newline="") if options["out"] else self.stdout
        try:
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(["user", "place_id", "rating"])
            for (visitor, place), liked in sorted(ratings.items()):
                writer.writerow([visitor, place, 5 if liked else 1])
        finally:
            if options["out"]:
                out.close()
        self.stderr.write(f"{len(ratings)} ratings exported")
