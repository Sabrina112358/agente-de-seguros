"""Busca BM25 simples (sem dependências) sobre trechos das CGs e das descrições comerciais.
Para produção: busca vetorial/híbrida (ex.: embeddings servidos na própria Domino)."""
import math
import re
import unicodedata
from collections import Counter

STOP = set("a o e de da do das dos em no na nos nas um uma para por com que se ao aos as os ou é ser sua seu meu minha qual quais como quando onde tem ter mais menos isso esse essa este esta pelo pela".split())


def normalizar(s):
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9 ]", " ", s)


def tokens(s):
    return [re.sub(r"(oes|aes|ais|eis|s)$", "", t) for t in normalizar(s).split() if len(t) > 2 and t not in STOP]


def criar_indice(docs, k1=1.4, b=0.75):
    tfs = [Counter(tokens(f"{d['secao']} {d['secao']} {d['texto']}")) for d in docs]
    lens = [sum(tf.values()) for tf in tfs]
    avg = sum(lens) / max(1, len(lens))
    df = Counter(t for tf in tfs for t in tf)
    n = len(docs)

    def buscar(pergunta, k=4):
        q = tokens(pergunta)
        res = []
        for d, tf, ln in zip(docs, tfs, lens):
            s = 0.0
            for t in q:
                f = tf.get(t)
                if not f:
                    continue
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * (f * (k1 + 1)) / (f + k1 * (1 - b + b * ln / avg))
            if s > 0:
                res.append({**d, "score": round(s, 3)})
        return sorted(res, key=lambda x: -x["score"])[:k]

    return buscar


def secoes_markdown(produto, md):
    """Quebra o .md comercial em seções '## ...' para indexar junto com a CG."""
    out = []
    for i, bloco in enumerate(re.split(r"\n(?=## )", md)):
        titulo, *resto = bloco.split("\n")
        out.append({"id": f"{produto}-desc-{i}", "fonte": "descricao_comercial",
                    "secao": re.sub(r"^#+\s*", "", titulo), "texto": "\n".join(resto).strip() or titulo})
    return out
