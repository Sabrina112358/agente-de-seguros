"""Loop do agente com Gemma (ou outro modelo aberto) via API compatível com OpenAI.
O código decide quando cada ferramenta roda e valida os argumentos, porque modelos
menores erram mais o formato das chamadas."""
import json
import re

from . import llm
from .ferramentas import criar_executor, definicoes

MAX_PASSOS = 10


def prompt_sistema(store, parceiro_id):
    p = store["parceiros"][parceiro_id]["parceiro"]
    produtos = "\n".join(f"- {x['id']}: {x['nome']}. {x['resumo']}" for x in store["produtos"].values())
    return f"""Você é o {p['assistente']}. Você vende seguros da Cardif dentro dos canais da {p['nome']}.
Responda sempre em português do Brasil, com tom {p['tom_de_voz']}. Mensagens curtas, de no máximo 3 frases.

Produtos:
{produtos}

Passos da venda:
1. Descubra o que o cliente quer proteger. Quando ele escolher, chame selecionar_produto.
2. Faça as perguntas de elegibilidade devolvidas pela ferramenta, uma por vez. Salve cada resposta com registrar_dado.
3. Mostre os planos com listar_ofertas. Quando o cliente escolher, chame selecionar_plano.
4. Peça os dados pendentes, um por mensagem, na ordem devolvida. Salve cada um com registrar_dado. Se vier erro, peça de novo.
5. Sem pendentes, chame gerar_proposta e peça confirmação e forma de pagamento (cartão ou pix).
6. Só chame emitir_apolice depois que o cliente confirmar.

Regras:
- Preços, coberturas, carências e regras vêm SOMENTE das ferramentas. Nunca invente valores.
- Para dúvidas, chame buscar_documentos e responda só com os trechos devolvidos, citando a seção. Se não houver resposta, diga que não sabe e ofereça um atendente.
- Telemedicina, assistências 24h e sorteio estão na descrição comercial, não nas Condições Gerais.
- Não dê conselho médico, jurídico ou financeiro.
- Cliente inelegível: explique com gentileza e não contorne a regra.
- Sinistro, reclamação ou pedido de humano: chame transferir_atendente.
- Em perguntas de sim/não ou escolha simples, chame sugerir_respostas para mostrar botões."""


# ---------- modo "prompt": para modelos/servidores sem tool calling nativo ----------
def instrucoes_modo_prompt(defs):
    lista = "\n".join(f"- {d['name']}({json.dumps(d['input_schema']['properties'], ensure_ascii=False)}): {d['description']}" for d in defs)
    return ("\n\nFerramentas disponíveis:\n" + lista +
            '\n\nPara usar uma ferramenta, responda APENAS com um bloco:\n```json\n{"ferramenta": "nome", "argumentos": {...}}\n```\n'
            "Você receberá o resultado e então continua. Para falar com o cliente, escreva texto normal sem bloco json.")


def extrair_chamada_do_texto(texto):
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", texto, re.S) or re.search(r'(\{\s*"ferramenta".*\})', texto, re.S)
    if not m:
        return None
    try:
        j = json.loads(m.group(1))
    except json.JSONDecodeError:
        return None
    if not j.get("ferramenta"):
        return None
    return {"name": j["ferramenta"], "args": j.get("argumentos") or {}, "resto": texto.replace(m.group(0), "").strip()}


# ---------- validação de argumentos contra o schema ----------
def validar_args(d, args):
    if not d:
        return "ferramenta desconhecida"
    if not isinstance(args, dict):
        return "argumentos devem ser um objeto"
    props, req = d["input_schema"]["properties"], d["input_schema"]["required"]
    for k in req:
        if k not in args:
            return f"falta o argumento '{k}'"
    for k, v in args.items():
        p = props.get(k)
        if not p:
            return f"argumento '{k}' não existe"
        if p["type"] == "string" and not isinstance(v, str):
            return f"'{k}' deve ser texto"
        if p["type"] == "array" and not isinstance(v, list):
            return f"'{k}' deve ser lista"
        if "enum" in p and v not in p["enum"]:
            return f"'{k}' deve ser um de: {', '.join(p['enum'])}"
    return None


def estado_publico(s):
    return {k: s.get(k) for k in ("id", "parceiro", "canal", "status", "produto", "plano", "dados", "apolice")} | {
        "sessao_id": s["id"], "proposta": (s.get("proposta") or {}).get("id")}


def criar_agente(store, chat=None, modo=None):
    chat = chat or llm.chat
    modo = modo or llm.CONFIG["tool_mode"]
    defs = definicoes(store)
    por_nome = {d["name"]: d for d in defs}
    tools_openai = [{"type": "function", "function": {"name": d["name"], "description": d["description"], "parameters": d["input_schema"]}} for d in defs]
    executar = criar_executor(store)
    sistemas = {}

    def rodar(sessao, nome, args):
        erro = validar_args(por_nome.get(nome), args)
        r = {"erro": f"Chamada inválida: {erro}"} if erro else executar(sessao, nome, args)
        sessao["log"].append({"ferramenta": nome, "entrada": args, "saida": r})
        return r

    def responder(sessao, texto_cliente):
        sessao["ui"] = []
        sessao["ultima_mensagem_cliente"] = texto_cliente
        n_eventos = len(sessao["eventos"])
        if sessao["parceiro"] not in sistemas:
            sistemas[sessao["parceiro"]] = prompt_sistema(store, sessao["parceiro"]) + (instrucoes_modo_prompt(defs) if modo == "prompt" else "")
        sessao["mensagens"].append({"role": "user", "content": texto_cliente})
        textos = []

        for _ in range(MAX_PASSOS):
            resp = chat([{"role": "system", "content": sistemas[sessao["parceiro"]]}, *sessao["mensagens"]],
                        tools_openai if modo == "native" else None)
            content = (resp.get("content") or "").strip()
            if modo == "native":
                calls = resp.get("tool_calls") or []
                msg = {"role": "assistant", "content": resp.get("content") or ""}
                if calls:
                    msg["tool_calls"] = calls
                sessao["mensagens"].append(msg)
                if content:
                    textos.append(content)
                if not calls:
                    break
                for tc in calls:
                    a = tc["function"].get("arguments")
                    try:
                        args = json.loads(a or "{}") if isinstance(a, str) else a
                    except json.JSONDecodeError:
                        args = None
                    r = {"erro": "Argumentos não são JSON válido"} if args is None else rodar(sessao, tc["function"]["name"], args)
                    sessao["mensagens"].append({"role": "tool", "tool_call_id": tc.get("id"), "name": tc["function"]["name"],
                                                "content": json.dumps(r, ensure_ascii=False)})
            else:
                sessao["mensagens"].append({"role": "assistant", "content": resp.get("content") or ""})
                ch = extrair_chamada_do_texto(content)
                if not ch:
                    if content:
                        textos.append(content)
                    break
                if ch["resto"]:
                    textos.append(ch["resto"])
                r = rodar(sessao, ch["name"], ch["args"])
                sessao["mensagens"].append({"role": "user", "content": f"Resultado de {ch['name']}: {json.dumps(r, ensure_ascii=False)}"})

        if not textos:
            textos.append("Desculpe, me perdi aqui. Pode repetir, por favor?")
        return {"textos": textos, "ui": sessao["ui"], "eventos": sessao["eventos"][n_eventos:], "estado": estado_publico(sessao)}

    return responder
