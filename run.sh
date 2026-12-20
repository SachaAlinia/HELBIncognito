#!/usr/bin/env bash
# Prépare Python et la base de données, puis démarre le serveur, le suivi des manches et les agents.
# Reproducible Ubuntu startup.
set -euo pipefail
cd -- "$(dirname -- "$0")"
# The course VM ships Python 3.8 and pip, without a recent system Python.
if ! .venv/bin/python -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
    if python3 -c 'import sys, ensurepip; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
        python3 -m venv .venv
    else
        python3 -m pip install --target .venv-tools uv==0.14.0
        .venv-tools/bin/uv venv --python 3.12 --seed .venv
    fi
fi
.venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
# Install CPU inference by default without blocking the game on a missing wheel.
if [[ "${HELB_INSTALL_LOCAL:-1}" == 1 ]]; then
    if ! .venv/bin/python -m pip install --disable-pip-version-check -r requirements-local.txt; then
        echo "WARNING: Local AI installation failed. Retry bash run.sh with network access." >&2
    fi
fi
.venv/bin/python manage.py migrate --noinput
.venv/bin/python manage.py tick_games &
worker_pid=$!
.venv/bin/python manage.py run_agents &
agents_pid=$!
trap 'kill "$worker_pid" "$agents_pid" 2>/dev/null || true' EXIT INT TERM
.venv/bin/python manage.py runserver "${HELB_BIND:-127.0.0.1:8000}" --noreload
