#!/usr/bin/env bash
# Render build: install, collect static, migrate, idempotent seed.
set -o errexit
pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py migrate --noinput
python manage.py seed_demo
