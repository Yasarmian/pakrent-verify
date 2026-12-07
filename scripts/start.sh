#!/bin/sh
# Container entrypoint: apply migrations, then start Gunicorn.
# Demonstration reference data (fictional stations, demo district, templates) is seeded only in DEMO_MODE.
set -e
python manage.py migrate --noinput
if [ "${DEMO_MODE:-true}" = "true" ]; then
  python manage.py seed_reference_data
fi
exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-8000}" --workers "${WEB_CONCURRENCY:-3}" \
  --timeout 60 --access-logfile - --forwarded-allow-ips="*"
