#!/bin/sh
# Container start: prepare the database, then serve. Safe to run on every start.
set -e
python app/manage.py migrate --noinput
python app/manage.py purge_planner_logs --apply
python app/manage.py clearsessions
if [ -n "$DJANGO_SUPERUSER_USERNAME" ] && [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
  python app/manage.py createsuperuser --noinput --email "${DJANGO_SUPERUSER_EMAIL:-}" \
    || echo "Staff account already exists."
fi
# Threads, not extra processes: one process holds the place catalog (about 200 MB).
exec gunicorn --chdir app travel_site.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" --worker-class gthread \
  --workers "${WEB_CONCURRENCY:-1}" --threads "${WEB_THREADS:-4}" \
  --timeout 120 --graceful-timeout 30 --access-logfile - --error-logfile -
