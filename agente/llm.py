"""Cliente do modelo via API compatível com OpenAI Chat Completions.

Na Domino: o endpoint de LLM (ambiente "Domino vLLM") é compatível com OpenAI.
O token é lido de http://localhost:8899/access-token dentro do app/job e renovado a cada chamada.

Variáveis de ambiente:
  LLM_BASE_URL    URL do endpoint (aba "Calling" do endpoint na Domino). Padrão: Ollama local.
  LLM_MODEL       nome do modelo no endpoint. Padrão: gemma4
  LLM_API_KEY     token fixo (opcional). Se vazio, tenta LLM_TOKEN_URL.
  LLM_TOKEN_URL   padrão http://localhost:8899/access-token (Domino)
  LLM_TOOL_MODE   native | prompt
  LLM_TEMPERATURE padrão 0.2
"""
import json
import os
import urllib.request

CONFIG = {
    "base_url": os.getenv("LLM_BASE_URL", "http://localhost:11434/v1").rstrip("/"),
    "model": os.getenv("LLM_MODEL", "gemma4"),
    "api_key": os.getenv("LLM_API_KEY", ""),
    "token_url": os.getenv("LLM_TOKEN_URL", "http://localhost:8899/access-token"),
    "tool_mode": os.getenv("LLM_TOOL_MODE", "native"),
    "temperature": float(os.getenv("LLM_TEMPERATURE", "0.2")),
}


def _token():
    if CONFIG["api_key"]:
        return CONFIG["api_key"]
    try:
        with urllib.request.urlopen(CONFIG["token_url"], timeout=3) as r:
            return r.read().decode().strip()
    except Exception:
        return ""  # fora da Domino (ex.: Ollama local) não precisa de token


def chat(messages, tools=None):
    """Faz uma chamada e devolve {"content": str, "tool_calls": list}."""
    body = {"model": CONFIG["model"], "messages": messages, "temperature": CONFIG["temperature"], "stream": False}
    if tools:
        body["tools"] = tools
    headers = {"content-type": "application/json"}
    tok = _token()
    if tok:
        headers["authorization"] = f"Bearer {tok}"
    req = urllib.request.Request(f"{CONFIG['base_url']}/chat/completions", data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            j = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"LLM {e.code}: {e.read()[:300].decode(errors='replace')}") from e
    m = (j.get("choices") or [{}])[0].get("message") or {}
    return {"content": m.get("content") or "", "tool_calls": m.get("tool_calls") or []}
