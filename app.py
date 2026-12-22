"""API HTTP + chat do agente. Na Domino roda como App (ver app.sh).
Sessões em memória: reiniciar o app apaga as conversas."""
import os
import threading
import uuid

from flask import Flask, jsonify, request, send_from_directory

from agente.agente import criar_agente, estado_publico
from agente.llm import limite_excedido
from agente.store import carregar

store = carregar()
responder = criar_agente(store)
sessoes, travas = {}, {}
app = Flask(__name__, static_folder=None)
PUBLIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "public")


def erro(msg, status):
    return jsonify({"erro": msg}), status


@app.get("/")
def index():
    return send_from_directory(PUBLIC, "index.html")


@app.get("/v1/parceiros/<pid>")
def parceiro(pid):
    p = store["parceiros"].get(pid)
    return jsonify(p["parceiro"]) if p else erro("parceiro não encontrado", 404)


@app.get("/v1/parceiros/<pid>/catalogo")
def catalogo(pid):
    p = store["parceiros"].get(pid)
    if not p:
        return erro("parceiro não encontrado", 404)
    prods = [{k: x[k] for k in ("id", "nome", "resumo", "susep")} for x in store["produtos"].values()]
    return jsonify({"ofertas": p["ofertas"], "produtos": prods})


@app.post("/v1/parceiros/<pid>/sessoes")
def nova_sessao(pid):
    if pid not in store["parceiros"]:
        return erro("parceiro não encontrado", 404)
    canal = (request.get_json(silent=True) or {}).get("canal", "plugin")
    s = {"id": str(uuid.uuid4()), "parceiro": pid, "canal": canal, "status": "em_andamento", "produto": None, "plano": None,
         "dados": {}, "proposta": None, "apolice": None, "mensagens": [], "eventos": [], "log": [], "ui": []}
    sessoes[s["id"]], travas[s["id"]] = s, threading.Lock()
    p = store["parceiros"][pid]["parceiro"]
    return jsonify({**estado_publico(s),
                    "boas_vindas": f"Oi! Eu sou o {p['assistente']}. Posso te ajudar a proteger sua casa ou cuidar de você e da sua família. O que você procura?",
                    "opcoes": ["Proteger minha casa", "Cuidar da minha saúde e bem-estar", "Tirar uma dúvida"]}), 201


@app.post("/v1/sessoes/<sid>/mensagens")
def mensagem(sid):
    s = sessoes.get(sid)
    if not s:
        return erro("sessão não encontrada", 404)
    texto = (request.get_json(silent=True) or {}).get("texto")
    if not isinstance(texto, str) or not texto.strip():
        return erro("campo 'texto' obrigatório", 400)
    if not travas[sid].acquire(blocking=False):
        return erro("aguarde a resposta anterior", 409)
    try:
        return jsonify(responder(s, texto[:2000]))
    except Exception as e:  # noqa: BLE001
        app.logger.exception("falha no agente (sessão %s)", sid)  # o detalhe técnico fica só no log
        if limite_excedido(e):
            return erro("Estou com muitos atendimentos agora. Aguarde um minuto e envie sua mensagem de novo, por favor.", 503)
        return erro("Tive um problema para responder agora. Pode enviar sua mensagem de novo, por favor?", 502)
    finally:
        travas[sid].release()


@app.get("/v1/sessoes/<sid>")
def sessao(sid):
    s = sessoes.get(sid)
    if not s:
        return erro("sessão não encontrada", 404)
    return jsonify({**estado_publico(s), "eventos": s["eventos"], "log_ferramentas": s["log"]})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8888")), threaded=True)
