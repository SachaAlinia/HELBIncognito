#!/usr/bin/env bash
# Vérification de Python et démarrage sous Ubuntu simplifiés avec OpenAI Codex.
set -euo pipefail

# Rejoindre le dossier de manage.py même si le script est lancé depuis ailleurs.
cd -- "$(dirname -- "$0")"
python_bin=".venv/bin/python"

has_supported_python() {
    "$1" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null
}

# Réutiliser l'environnement du projet. Si le Python de la VM est trop ancien,
# uv installe un interpréteur compatible dans l'environnement du projet.
if ! has_supported_python "$python_bin"; then
    if has_supported_python python3 && python3 -c 'import ensurepip' 2>/dev/null; then
        python3 -m venv .venv
    else
        python3 -m pip install --target .venv-tools uv==0.14.0
        .venv-tools/bin/uv venv --python 3.12 --seed .venv
    fi
fi

"$python_bin" -m pip install --disable-pip-version-check -r requirements.txt

# Une installation incomplète du modèle local laisse le jeu manuel disponible.
if [[ "${HELB_INSTALL_LOCAL:-1}" == 1 ]]; then
    if ! "$python_bin" -m pip install --disable-pip-version-check -r requirements-local.txt; then
        echo "WARNING: Local AI installation failed. Retry bash run.sh with network access." >&2
    fi
fi

"$python_bin" manage.py migrate --noinput

# Les manches et les agents avancent même quand aucun navigateur n'est ouvert.
# $! contient l'identifiant du dernier processus lancé en arrière-plan.
"$python_bin" manage.py tick_games &
timer_pid=$!
"$python_bin" manage.py run_agents &
agents_pid=$!

# Arrêter les deux processus quand le serveur s'arrête ou en cas de Ctrl+C.
trap 'kill "$timer_pid" "$agents_pid" 2>/dev/null || true' EXIT INT TERM
"$python_bin" manage.py runserver "${HELB_BIND:-127.0.0.1:8000}" --noreload
