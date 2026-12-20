#!/bin/sh
# Container start: prepare the database, then run the web server.
set -e
python manage.py migrate --noinput
python manage.py ensure_admin
if [ "$LOAD_DEMO_DATA" = "true" ]; then python manage.py seed_demo; fi
exec gunicorn config.wsgi --bind 0.0.0.0:8000 --workers 3 --access-logfile -
