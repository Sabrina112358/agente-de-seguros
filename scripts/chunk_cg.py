"""Quebra o texto das Condições Gerais em trechos por seção/cláusula.
Uso: python3 -I scripts/chunk_cg.py <texto.txt> <produto> <versao> <saida.json>
"""
import json, re, sys

src, produto, versao, out = sys.argv[1:5]
text = open(src, encoding="utf-8").read().replace("\\", "")
text = re.sub(r"Classifica on : Internal|Microsoft Word - .*?\n", "", text)
text = text.replace("Obje vo", "Objetivo").replace("Garan dos", "Garantidos").replace(" ti", "ti")
lines = [l.strip() for l in text.split("\n")]

heading = re.compile(
    r"^(\d{1,2}\. [A-ZÇÃÕÉÍÓÚÂÊ][A-ZÇÃÕÉÍÓÚÂÊ ,/\-]{3,})$"          # vida: "3. COBERTURAS"
    r"|^(Cobertura (de |Pagamento )?[A-ZÁ-Úa-zá-ú ]{3,60})$"           # residencial: coberturas
    r"|^(Definições|Canais de Distribuição|Público-alvo|Objetivo do Seguro|Bens Cobertos pelo Seguro|Riscos Cobertos"
    r"|Riscos Excluídos.*|Forma de Contratação|Limite Máximo de Indenização|Âmbito Geográfico|Aceitação do Seguro"
    r"|Vigência e Renovação do Seguro|Obrigações do Segurado|Concorrência de Apólices|Pagamento do Prêmio"
    r"|Cancelamento do Seguro|Redução e Reintegração.*|Documentos Necessários.*|Regulação e Liquidação.*"
    r"|Recusa de Sinistro|Perda de Direitos|Salvados|Atualização de Valores|Sub-rogação de Direitos|Prescrição"
    r"|Foro|Cessão de Direitos|Disposições Gerais|Assistência.*)$"
)

sections, cur, buf = [], "Introdução", []
ctx, expect_ctx = "", False   # ctx = cobertura das Condições Especiais em que estamos
for l in lines:
    if "....." in l:          # linhas do índice
        continue
    if l == "CONDIÇÕES ESPECIAIS":
        expect_ctx = True; continue
    if expect_ctx and l:
        expect_ctx = False; ctx = l
        if buf: sections.append((cur, buf))
        cur, buf = ctx, []; continue
    if heading.match(l) and len(l) < 80:
        if buf: sections.append((cur, buf))
        cur, buf = (f"{ctx} › {l}" if ctx and l[0].isdigit() else l), []
    elif l:
        buf.append(l)
if buf: sections.append((cur, buf))

chunks, MAX = [], 1800
for title, body in sections:
    part, n = "", 1
    for para in body:
        if len(part) + len(para) > MAX and part:
            chunks.append((title, n, part.strip())); part, n = "", n + 1
        part += para + "\n"
    if part.strip(): chunks.append((title, n, part.strip()))

data = {"produto": produto, "versao": versao, "fonte": src.split("/")[-1],
        "trechos": [{"id": f"{produto}-{i:03d}", "secao": t, "parte": n, "texto": x}
                    for i, (t, n, x) in enumerate(chunks)]}
json.dump(data, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(out, len(data["trechos"]), "trechos;", len(sections), "seções")
