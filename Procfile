release: python manage.py migrate --noinput && python manage.py collectstatic --noinput
web: gunicorn config.wsgi --access-logfile - --error-logfile - --capture-output --log-level debug
worker: celery -A config worker -l info
beat: celery -A config beat -l info