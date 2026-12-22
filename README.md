# Agente de seguros – demo white-label na Domino

MVP conversacional: um agente que vende **Casa Protegida** e **Proteção Bem-Estar** no layout do parceiro, exposto por uma API HTTP. Roda como **App na Domino** e usa um modelo do **gateway de LLM da Domino**, sem chave. Modelo atual: Llama 3.3 70B.

```
Domino
├── Gateway de LLM (painel "Gateway LLMs" do workspace)  ← Llama 3.3 70B, Gemma e outros
└── App (este projeto, app.sh)  ── Flask: chat + API v1/...  ── chama o gateway pelo cliente do MLflow
```

## Deploy na Domino
1. **Suba esta pasta** no projeto (ou conecte o Git). O ambiente precisa ter o pacote `mlflow`; ele não está no `requirements.txt` para não trocar a versão da Domino.
2. **Confira o modelo** no `app.sh`: `LLM_MODEL` é o nome do endpoint, como aparece no código copiado do painel *Gateway LLMs*.
3. **Teste no workspace**: `PORT=8890 bash app.sh` (a 8888 fica ocupada no workspace).
4. **Sync All** e publique em *Deployments > Apps*. A Domino instala o `requirements.txt` e roda o `app.sh` na porta 8888.

Os valores do `app.sh` são padrões: uma variável de ambiente do projeto com o mesmo nome tem prioridade.

**Erros do modelo:** o cliente vê uma mensagem amigável e o detalhe técnico fica no log do App. No gateway, respostas 429 são repetidas automaticamente (até 4 vezes, cerca de 30 s).

**Alternativa, endpoint próprio (vLLM):** `LLM_BACKEND=openai` com `LLM_BASE_URL` e `LLM_MODEL` da aba *Calling*. O token é lido de `http://localhost:8899/access-token`.

## Rodar fora da Domino (opcional)
```bash
pip install -r requirements.txt
ollama pull gemma4                      # ou qualquer servidor compatível com OpenAI
python app.py                           # http://localhost:8888
python -m unittest -v                   # testes com modelo simulado
```

Padrões do código; o `app.sh` define outros para a Domino.

| Variável | Padrão | Uso |
|---|---|---|
| `LLM_BACKEND` | `openai` | `domino` para o gateway da Domino |
| `MLFLOW_HTTP_REQUEST_MAX_RETRIES` | do MLflow | Novas tentativas no gateway (`app.sh` usa 4) |
| `LLM_BASE_URL` | `http://localhost:11434/v1` | Endpoint compatível com OpenAI (Domino vLLM, Ollama, LM Studio) |
| `LLM_MODEL` | `gemma4` | Nome do modelo, ou do endpoint no gateway |
| `LLM_API_KEY` | vazio | Token fixo. Se vazio, usa `LLM_TOKEN_URL` |
| `LLM_TOKEN_URL` | `http://localhost:8899/access-token` | Token da Domino |
| `LLM_TOOL_MODE` | `native` | `prompt` se o endpoint não suportar tool calling |
| `LLM_TEMPERATURE` | `0.2` | Baixa para respostas previsíveis |
| `PORT` | `8888` | Porta do app |

## Onde fica cada coisa
| Pasta | O que é | Quem edita |
|---|---|---|
| `data/produtos/*.json` | Produto: coberturas, LMI/capitais, carência, franquia, exclusões. Independe do parceiro. | Produto (seguradora) |
| `data/ofertas/<parceiro>.json` | **De-para** parceiro × plano → preço fixo, SKU do parceiro, vigência do preço. Também tema visual e tom de voz. | Comercial / parceiro |
| `data/dados_obrigatorios/*.json` | Campos por seguro, em ordem de **prioridade**, com validação, LGPD e perguntas de **elegibilidade** que bloqueiam a venda. | Produto / compliance |
| `data/descricoes/*.md` | Descrição comercial: serviços que **não estão na CG** (assistências 24h, telemedicina, sorteio). `[confirmar]` = pendente. | Marketing / produto |
| `data/cg/*.json` | Condições Gerais quebradas por seção (gerado por `scripts/chunk_cg.py`). | Gerado do PDF |
| `agente/ferramentas.py` | Ferramentas do agente e travas de negócio. | Dev |
| `agente/agente.py` | Prompt, loop do agente e validação dos argumentos. | Dev |
| `agente/llm.py` | Cliente do modelo (gateway da Domino ou API OpenAI). | Dev |
| `app.py` / `app.sh` | API HTTP + chat / entrada do App Domino. | Dev |
| `public/index.html` | Chat que lê o tema do parceiro pela API. | Dev |

## API
- `GET  v1/parceiros/:id` → tema e nome do assistente
- `GET  v1/parceiros/:id/catalogo` → ofertas (de-para) e produtos
- `POST v1/parceiros/:id/sessoes` `{canal}` → abre conversa
- `POST v1/sessoes/:id/mensagens` `{texto}` → `{textos, ui, eventos, estado}`
- `GET  v1/sessoes/:id` → estado, eventos e log de ferramentas (auditoria)

`ui` traz blocos que o canal renderiza do seu jeito (`planos`, `resumo`, `opcoes`).

## Atualizar a CG
```bash
python3 -I scripts/chunk_cg.py cg.txt bem_estar "15414.607018/2025-17 (v03/2026)" data/cg/bem_estar.json
```

## Limitações conhecidas
- Sessões em memória do App (somem ao reiniciar e não escalam para mais de uma réplica).
- App Domino exige login Domino: serve para demo interna, não para parceiro externo chamar a API.
- Servidor de desenvolvimento do Flask; para produção usar gunicorn.
- Busca por palavras-chave (BM25), não semântica.
- Pagamento e emissão simulados; aceite reconhecido por palavras-chave.
