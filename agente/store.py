"""Camada de dados: lê os JSON/MD de data/. Trocar por banco depois sem mudar as ferramentas."""
import json
from datetime import date
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def _json(p):
    return json.loads((DATA / p).read_text(encoding="utf-8"))


def carregar():
    produtos, campos, cg, descricoes, parceiros = {}, {}, {}, {}, {}
    for f in sorted((DATA / "produtos").glob("*.json")):
        p = _json(f"produtos/{f.name}")
        produtos[p["id"]] = p
        campos[p["id"]] = sorted(_json(f"dados_obrigatorios/{p['id']}.json")["campos"], key=lambda c: c["prioridade"])
        cg[p["id"]] = _json(p["condicoes_gerais"]["arquivo"])
        descricoes[p["id"]] = (DATA / p["descricao_comercial"]).read_text(encoding="utf-8")
    for f in sorted((DATA / "ofertas").glob("*.json")):
        o = _json(f"ofertas/{f.name}")
        parceiros[o["parceiro"]["id"]] = o
    return {"produtos": produtos, "campos": campos, "cg": cg, "descricoes": descricoes, "parceiros": parceiros}


def oferta_vigente(store, parceiro_id, produto, plano, hoje=None):
    """De-para: oferta vigente de um parceiro para produto+plano na data."""
    dia = (hoje or date.today()).isoformat()
    for o in store["parceiros"].get(parceiro_id, {}).get("ofertas", []):
        v = o["vigencia_preco"]
        if o["produto"] == produto and o["plano"] == plano and v["de"] <= dia <= v["ate"]:
            return o
    return None
