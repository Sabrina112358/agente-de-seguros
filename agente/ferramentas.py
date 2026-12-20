"""Ferramentas que o agente pode chamar. Toda regra de negócio (preço, elegibilidade,
campos obrigatórios, emissão) é garantida AQUI, no código, e não pelo modelo."""
import random
import re
import string
import time
from datetime import date, datetime, timezone

from .busca import criar_indice, secoes_markdown
from .store import oferta_vigente


def brl(v):
    return "R$ " + f"{v:.2f}".replace(".", ",")


# ---------- validações ----------
def _cpf(v):
    c = re.sub(r"\D", "", str(v))
    if len(c) != 11 or len(set(c)) == 1:
        return "CPF inválido"
    def dv(n):
        s = sum(int(c[i]) * (n + 1 - i) for i in range(n))
        return (s * 10) % 11 % 10
    return None if dv(9) == int(c[9]) and dv(10) == int(c[10]) else "CPF inválido"


VALIDADORES = {
    "cpf": _cpf,
    "cep": lambda v: None if re.fullmatch(r"\d{5}-?\d{3}", str(v).strip()) else "CEP inválido (ex: 01310-100)",
    "email": lambda v: None if re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", str(v).strip()) else "E-mail inválido",
    "nome_completo": lambda v: None if len(str(v).split()) >= 2 else "Informe nome e sobrenome",
    "data": lambda v: None if re.fullmatch(r"\d{2}/\d{2}/\d{4}", str(v).strip()) else "Use o formato dd/mm/aaaa",
}
NORMALIZAR = {
    "cpf": lambda v: re.sub(r"\D", "", str(v)),
    "cep": lambda v: (lambda d: f"{d[:5]}-{d[5:]}")(re.sub(r"\D", "", str(v))),
}


def idade(ddmmaaaa, hoje=None):
    hoje = hoje or date.today()
    d, m, a = map(int, ddmmaaaa.split("/"))
    return hoje.year - a - ((hoje.month, hoje.day) < (m, d))


def sim_nao(v):
    s = str(v).lower().strip()
    if s in ("sim", "s", "true", "yes", "verdadeiro"):
        return True
    if s in ("nao", "não", "n", "false", "no", "falso"):
        return False
    return None


# ---------- definições (JSON Schema) ----------
def _tool(name, description, properties):
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}}


def definicoes(store):
    produtos = list(store["produtos"])
    return [
        _tool("listar_ofertas", "Lista os seguros e planos que este parceiro vende, com preço fixo oficial. Use para apresentar opções ou quando o cliente perguntar preço. Mostra cartões de plano ao cliente quando 'produto' é informado.",
              {"produto": {"type": "string", "enum": produtos + ["todos"], "description": "Filtra por produto; 'todos' lista tudo."}}),
        _tool("detalhar_produto", "Retorna coberturas, capitais/LMI, carência, franquia, vigência e exclusões resumidas de um produto.",
              {"produto": {"type": "string", "enum": produtos}}),
        _tool("buscar_documentos", "Busca trechos nas Condições Gerais (CG) e na descrição comercial do produto para responder dúvidas do cliente.",
              {"produto": {"type": "string", "enum": produtos},
               "pergunta": {"type": "string", "description": "A dúvida do cliente reescrita com termos de seguro."}}),
        _tool("selecionar_produto", "Registra o produto que o cliente quer contratar e devolve os dados pendentes em ordem de prioridade (primeiro as perguntas de elegibilidade).",
              {"produto": {"type": "string", "enum": produtos}}),
        _tool("selecionar_plano", "Registra o plano escolhido e devolve o preço oficial do de-para do parceiro.",
              {"plano": {"type": "string", "description": "Id do plano, ex: 12m, 24m, unico, essencial, ampliado."}}),
        _tool("registrar_dado", "Valida e salva UM dado informado pelo cliente. Para perguntas sim/não envie 'sim' ou 'nao'. Devolve erro de validação ou a lista do que ainda falta.",
              {"campo": {"type": "string", "description": "Id do campo, conforme a lista de pendentes."}, "valor": {"type": "string"}}),
        _tool("gerar_proposta", "Gera o resumo da contratação para o cliente conferir. Só funciona com produto, plano e todos os dados obrigatórios preenchidos.", {}),
        _tool("emitir_apolice", "Emite o seguro depois que o cliente confirmou explicitamente o resumo e escolheu a forma de pagamento.",
              {"forma_pagamento": {"type": "string", "enum": ["cartao_parceiro", "pix"]}}),
        _tool("sugerir_respostas", "Mostra botões de resposta rápida ao cliente (2 a 4 opções curtas).",
              {"opcoes": {"type": "array", "items": {"type": "string"}}}),
        _tool("transferir_atendente", "Transfere para um atendente humano (pedido do cliente, reclamação, sinistro ou dúvida sem resposta nos documentos).",
              {"motivo": {"type": "string"}}),
    ]


# ---------- execução ----------
def criar_executor(store):
    indices = {}
    for p in store["produtos"]:
        trechos = [{**t, "fonte": "condicoes_gerais"} for t in store["cg"][p]["trechos"]]
        indices[p] = criar_indice(trechos + secoes_markdown(p, store["descricoes"][p]))

    def campos_aplicaveis(s):
        return [c for c in store["campos"].get(s["produto"], [])
                if not c.get("somente_planos") or (s["plano"] and s["plano"] in c["somente_planos"])]

    def pendentes(s):
        return [{"campo": c["id"], "pergunta": c["rotulo"], "tipo": c["tipo"]}
                for c in campos_aplicaveis(s) if c.get("obrigatorio") and c["id"] not in s["dados"]]

    def preco_texto(o):
        return f"{o['parcelas']}x de {brl(o['preco_parcela'])}" if o.get("parcelas") else f"{brl(o['preco_mensal'])}/mês"

    def evento(s, tipo, **dados):
        s["eventos"].append({"tipo": tipo, "em": datetime.now(timezone.utc).isoformat(), **dados})

    def listar_ofertas(s, produto):
        produto = None if produto == "todos" else produto
        parc = store["parceiros"][s["parceiro"]]
        lista = [{"produto": o["produto"], "plano": o["plano"], "nome": o["nome"], "preco": preco_texto(o)}
                 for o in parc["ofertas"] if not produto or o["produto"] == produto]
        if produto:
            s["ui"].append({"tipo": "planos", "produto": produto, "nome_produto": store["produtos"][produto]["nome"], "planos": lista})
        return {"parceiro": parc["parceiro"]["nome"], "ofertas": lista,
                "brindes": [b for b in parc.get("brindes", []) if not produto or b["produto"] == produto]}

    def detalhar_produto(s, produto):
        evento(s, "produto.visualizado", produto=produto)
        return {k: v for k, v in store["produtos"][produto].items() if k not in ("descricao_comercial", "condicoes_gerais")}

    def buscar_documentos(s, produto, pergunta):
        r = indices[produto](pergunta, 4)
        if not r:
            return {"encontrado": False, "orientacao": "Nada encontrado. Diga que não tem essa informação e ofereça um atendente."}
        return {"encontrado": True,
                "trechos": [{"id": t["id"], "fonte": t["fonte"], "secao": t["secao"], "texto": t["texto"][:1500]} for t in r],
                "orientacao": "Responda só com base nestes trechos, em linguagem simples, citando a seção. Se os trechos não respondem, diga que não sabe."}

    def selecionar_produto(s, produto):
        if s.get("apolice"):
            return {"erro": "Esta conversa já tem um seguro emitido."}
        if s["produto"] != produto:
            s.update(produto=produto, plano=None, dados={}, proposta=None, status="em_andamento")
        evento(s, "produto.selecionado", produto=produto)
        return {"produto": produto, "pendentes": pendentes(s)}

    def selecionar_plano(s, plano):
        if not s["produto"]:
            return {"erro": "Selecione o produto antes."}
        o = oferta_vigente(store, s["parceiro"], s["produto"], plano)
        if not o:
            validos = [x["plano"] for x in store["parceiros"][s["parceiro"]]["ofertas"] if x["produto"] == s["produto"]]
            return {"erro": f"Plano '{plano}' não existe ou não está vigente para este parceiro.", "planos_validos": validos}
        s.update(plano=plano, proposta=None)
        evento(s, "plano.selecionado", produto=s["produto"], plano=plano, sku=o["sku_parceiro"])
        return {"plano": plano, "nome": o["nome"], "preco": preco_texto(o), "pendentes": pendentes(s)}

    def registrar_dado(s, campo, valor):
        if not s["produto"]:
            return {"erro": "Selecione o produto antes."}
        if s["status"] == "inelegivel":
            return {"erro": "Cliente inelegível para este produto.", "motivo": s.get("motivo_recusa")}
        d = next((c for c in campos_aplicaveis(s) if c["id"] == campo), None)
        if not d:
            return {"erro": f"Campo '{campo}' não existe para este produto.", "pendentes": pendentes(s)}
        v = valor
        if d["tipo"] == "elegibilidade" and "esperado" in d:
            v = sim_nao(valor)
            if v is None:
                return {"erro": "Resposta precisa ser sim ou não."}
        elif d.get("validacao"):
            e = VALIDADORES[d["validacao"]](valor)
            if e:
                return {"erro": e}
            v = NORMALIZAR.get(d["validacao"], lambda x: str(x).strip())(valor)
        recusa = None
        if "esperado" in d and v != d["esperado"]:
            recusa = d["motivo_recusa"]
        if "idade_min" in d:
            i = idade(v)
            if not d["idade_min"] <= i <= d["idade_max"]:
                recusa = f"{d['motivo_recusa']} (idade informada: {i})"
        if recusa:
            s.update(status="inelegivel", motivo_recusa=recusa)
            evento(s, "elegibilidade.recusada", produto=s["produto"], campo=campo)
            return {"inelegivel": True, "motivo": recusa, "orientacao": "Explique com empatia e ofereça o outro produto, se fizer sentido."}
        s["dados"][campo] = v
        p = pendentes(s)
        if d["tipo"] == "elegibilidade" and not any(x["tipo"] == "elegibilidade" for x in p):
            evento(s, "elegibilidade.aprovada", produto=s["produto"])
        return {"ok": True, "campo": campo, "pendentes": p}

    def gerar_proposta(s):
        if not s["produto"] or not s["plano"]:
            return {"erro": "Falta escolher produto e plano."}
        p = pendentes(s)
        if p:
            return {"erro": "Faltam dados obrigatórios.", "pendentes": p}
        prod = store["produtos"][s["produto"]]
        o = oferta_vigente(store, s["parceiro"], s["produto"], s["plano"])
        s["proposta"] = {
            "id": "PRP-" + "".join(random.choices(string.ascii_uppercase + string.digits, k=6)),
            "produto": prod["nome"], "plano": o["nome"], "preco": preco_texto(o), "sku_parceiro": o["sku_parceiro"],
            "seguradora": prod["seguradora"], "susep": prod["susep"], "titular": s["dados"]["nome"],
            "exclusoes": prod["exclusoes_resumo"], "arrependimento_dias": prod["regras"]["arrependimento_dias"],
        }
        s["status"] = "aguardando_aceite"
        s["ui"].append({"tipo": "resumo", **s["proposta"]})
        evento(s, "proposta.gerada", proposta=s["proposta"]["id"], preco=s["proposta"]["preco"])
        return {"proposta": s["proposta"], "orientacao": "Peça ao cliente para conferir e confirmar explicitamente, e pergunte a forma de pagamento."}

    def emitir_apolice(s, forma_pagamento):
        if not s.get("proposta") or s["status"] != "aguardando_aceite":
            return {"erro": "Gere a proposta e obtenha a confirmação do cliente antes."}
        # Trava: o aceite precisa estar na ÚLTIMA mensagem do cliente, não só na interpretação do modelo.
        ultima = (s.get("ultima_mensagem_cliente") or "").lower()
        if not re.search(r"\b(sim|confirmo|aceito|pode emitir|quero contratar|fechado|ok|isso|pode|confirmar|pagar|cart[aã]o|pix)\b", ultima):
            return {"erro": "A última mensagem do cliente não é uma confirmação clara. Peça a confirmação."}
        s["apolice"] = {"certificado": "CDF-" + str(int(time.time() * 1000))[-8:], "proposta": s["proposta"]["id"],
                        "forma_pagamento": forma_pagamento, "emitida_em": datetime.now(timezone.utc).isoformat()}
        s["status"] = "emitido"
        evento(s, "apolice.emitida", **s["apolice"], sku=s["proposta"]["sku_parceiro"],
               cpf_mascarado=s["dados"]["cpf"][:3] + "******" + s["dados"]["cpf"][9:])
        return {**s["apolice"], "orientacao": "Parabenize, informe o nº do certificado, início de vigência/carência e o direito de arrependimento."}

    def sugerir_respostas(s, opcoes):
        s["ui"].append({"tipo": "opcoes", "opcoes": opcoes[:4]})
        return {"ok": True}

    def transferir_atendente(s, motivo):
        s["status"] = "transferido"
        evento(s, "atendimento.transferido", motivo=motivo)
        return {"ok": True, "orientacao": "Avise que um atendente vai continuar a conversa."}

    tools = {f.__name__: f for f in (listar_ofertas, detalhar_produto, buscar_documentos, selecionar_produto, selecionar_plano,
                                     registrar_dado, gerar_proposta, emitir_apolice, sugerir_respostas, transferir_atendente)}

    def executar(sessao, nome, args):
        fn = tools.get(nome)
        if not fn:
            return {"erro": f"Ferramenta desconhecida: {nome}"}
        try:
            return fn(sessao, **(args or {}))
        except Exception as e:  # noqa: BLE001 - erro vira resultado para o modelo corrigir
            return {"erro": str(e)}

    return executar
