# Agente de seguros – demo white-label (parceiro Magalu) na Domino

MVP conversacional: um agente com **Gemma** que vende **Casa Protegida** e **Proteção Bem-Estar** no layout do parceiro, exposto por uma API HTTP. Feito para rodar como **App na Domino**, chamando um **endpoint de LLM da Domino** (vLLM, compatível com OpenAI).

```
Domino
├── Endpoint de LLM (Models > Register > Endpoints, ambiente "Domino vLLM", GPU)  ← Gemma
└── App (este projeto, app.sh)  ── Flask: chat + API v1/...  ── chama o endpoint com o token da Domino
```

## Deploy na Domino
1. **Registrar o Gemma**: *Models > Register* (Hugging Face ou MLflow). Use o maior tamanho que o hardware de GPU suportar.
2. **Criar o endpoint**: aba *Endpoints* do modelo, ambiente **Domino vLLM**, hardware com GPU.
   Em *Configuration > Advanced > vLLM arguments*, ative chamada de ferramentas:
   `--enable-auto-tool-choice --tool-call-parser <parser do Gemma>` (confira o parser disponível na versão do vLLM da Domino).
   Se não for possível, use `LLM_TOOL_MODE=prompt` (abaixo).
3. **Variáveis de ambiente do projeto** (*Project settings > Environment variables*):
   - `LLM_BASE_URL` = URL da aba *Calling* do endpoint
   - `LLM_MODEL` = nome do modelo no endpoint
   - `LLM_TOOL_MODE` = `native` ou `prompt`
4. **Publicar o App**: suba esta pasta no projeto (ou conecte o Git) e publique em *Deployments > Apps*. A Domino roda o `app.sh`, que instala o Flask e sobe na porta 8888 em `0.0.0.0`.
   O token do endpoint é lido de `http://localhost:8899/access-token` a cada chamada (renovação automática).

## Rodar fora da Domino (opcional)
```bash
pip install -r requirements.txt
ollama pull gemma4                      # ou qualquer servidor compatível com OpenAI
python app.py                           # http://localhost:8888
python -m unittest -v                   # testes com modelo simulado
```

| Variável | Padrão | Uso |
|---|---|---|
| `LLM_BASE_URL` | `http://localhost:11434/v1` | Endpoint compatível com OpenAI (Domino vLLM, Ollama, LM Studio) |
| `LLM_MODEL` | `gemma4` | Nome do modelo |
| `LLM_API_KEY` | vazio | Token fixo. Se vazio, usa `LLM_TOKEN_URL` |
| `LLM_TOKEN_URL` | `http://localhost:8899/access-token` | Token da Domino |
| `LLM_TOOL_MODE` | `native` | `prompt` se o endpoint não suportar tool calling |
| `LLM_TEMPERATURE` | `0.2` | Baixa para respostas previsíveis |
| `PORT` | `8888` | Porta do app |

## Onde fica cada coisa
| Pasta | O que é | Quem edita |
|---|---|---|
| `data/produtos/*.json` | Produto: coberturas, LMI/capitais, carência, franquia, exclusões. Independe do parceiro. | Produto Cardif |
| `data/ofertas/<parceiro>.json` | **De-para** parceiro × plano → preço fixo, SKU do parceiro, vigência do preço. Também tema visual e tom de voz. | Comercial / parceiro |
| `data/dados_obrigatorios/*.json` | Campos por seguro, em ordem de **prioridade**, com validação, LGPD e perguntas de **elegibilidade** que bloqueiam a venda. | Produto / compliance |
| `data/descricoes/*.md` | Descrição comercial: serviços que **não estão na CG** (assistências 24h, telemedicina, sorteio). `[confirmar]` = pendente. | Marketing / produto |
| `data/cg/*.json` | Condições Gerais quebradas por seção (gerado por `scripts/chunk_cg.py`). | Gerado do PDF |
| `agente/ferramentas.py` | Ferramentas do agente e travas de negócio. | Dev |
| `agente/agente.py` | Prompt, loop do agente e validação dos argumentos. | Dev |
| `agente/llm.py` | Cliente do modelo (endpoint e token). | Dev |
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
