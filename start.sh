#!/usr/bin/env bash
# Lance le dashboard. Réglages optionnels dans config.env (voir config.env.exemple).
cd "$(dirname "$0")"
set -a; [ -f config.env ] && . ./config.env; set +a
exec .venv/bin/python server.py "$@"
