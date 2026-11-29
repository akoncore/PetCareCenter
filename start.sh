#!/bin/sh
set -eu
python manage.py migrate --noinput
python manage.py collectstatic --noinput
exec daphne -b 0.0.0.0 -p "${PORT:-8000}" --access-log /dev/null --websocket_timeout 3600 --websocket-max-message-size 2048 --websocket-max-frame-size 2048 settings.asgi:application
