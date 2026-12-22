#!/usr/bin/env bash
# Ponto de entrada do App na Domino. A Domino instala o requirements.txt sozinha.
# O gateway da Domino não usa chave: não coloque segredos neste arquivo.
set -e
cd "$(dirname "$0")"
export LLM_BACKEND="${LLM_BACKEND:-domino}"
export LLM_MODEL="${LLM_MODEL:-Meta-Llama-33-70B-Instruct-gw-llmaas}"
export LLM_TOOL_MODE="${LLM_TOOL_MODE:-prompt}"
export MLFLOW_HTTP_REQUEST_MAX_RETRIES="${MLFLOW_HTTP_REQUEST_MAX_RETRIES:-4}"
export PORT="${PORT:-8888}"
exec python -u app.py
