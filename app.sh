#!/usr/bin/env bash
# Ponto de entrada do App na Domino. Configure LLM_BASE_URL e LLM_MODEL nas variáveis de ambiente do projeto.
set -e
cd "$(dirname "$0")"
pip install --quiet -r requirements.txt
export PORT="${PORT:-8888}"
exec python app.py
