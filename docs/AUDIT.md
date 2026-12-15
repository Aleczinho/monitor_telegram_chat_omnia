# Auditoria técnica — Task 01

Documento produzido a partir da leitura do código real do repositório `git-telegram-monitor`
(e não das hipóteses do roadmap). Serve de base para a divisão em Tasks e para a
priorização de trabalho na branch `develop`.

> Roadmap de referência: *Monitor Telegram Chat Omnia — Roadmap conceitual v1.0*.

## 1. Stack atual (confirmada)

| Camada | Tecnologia verificada |
| --- | --- |
| Linguagem | Python 3.12+ (imagem Docker usa `python:3.12-slim`) |
| API | FastAPI + Uvicorn |
| Config/validação | Pydantic v2 + pydantic-settings |
| Persistência | SQLite via `aiosqlite` (arquivo único em volume Docker) |
| HTTP client | `httpx` (Telegram Bot API) |
| Testes/Lint | pytest, pytest-asyncio, Ruff |
| Deploy | Docker Compose + Docker Swarm/Portainer (`docker-stack.yml`) |
| CI/CD | GitHub Actions (`publish-container.yml`) |

O roadmap sugere Node/TypeScript + PostgreSQL. **A stack real é Python + SQLite.** A
recomendação é **manter a continuidade** desta stack: ela já entrega o núcleo
(eventos → fila → Telegram) com bons testes e é adequada ao volume atual.

## 2. Estrutura de diretórios

```text
app/
  __main__.py          entrada da API (uvicorn.run)
  main.py              fábrica da aplicação FastAPI, /health, /health/ready, /metrics
  config.py            Settings (pydantic-settings), segredos e validações
  models.py            modelos Pydantic de payload GitHub + Notification
  formatting.py        escape HTML, links restritos ao github.com, timestamps
  logging_config.py    log JSON estruturado
  security.py          validação HMAC SHA-256 e normalização do delivery ID
  queue_store.py       fila persistente SQLite (dedupe, lease, retry, retenção)
  telegram.py          cliente Telegram (HTML + botões inline)
  worker.py            worker de envio + modo HTTP opcional de observabilidade
  metrics.py           contadores em processo (formato Prometheus)
  observability.py     renderização de métricas + gauges da fila
  middleware.py        request-id e cabeçalhos de segurança
  handlers/            um formatador por tipo de evento + notification.py
  api/routes/webhook.py endpoint POST /webhooks/github
tests/                 testes unitários/integração (pytest)
.github/workflows/     CI e publicação de imagem
docker-compose.yml     execução local/Compose
docker-stack.yml       Stack Swarm (Portainer)
```

## 3. Como os eventos do GitHub entram

- **Webhook** (não há polling): `POST /webhooks/github`.
- Valida `X-Hub-Signature-256` (HMAC SHA-256 sobre o corpo bruto), `X-GitHub-Event`
  (regex `[a-z_]{1,64}`), `X-GitHub-Delivery` (UUID) e allowlist de repositório.
- Faz *dedupe* por `delivery_id` **e** pelo hash do corpo (evita replay com delivery
  alterado). Limita o tamanho do corpo (`WEBHOOK_MAX_BODY_BYTES`).
- Persiste antes de responder `202`; se o banco falhar, responde `503` para o GitHub
  reenviar.

## 4. Como as notificações são construídas e enviadas

- `handlers/dispatcher.py` mapeia tipo de evento → formatador de texto.
  Eventos: `pull_request`, `pull_request_review`, `issue_comment`, `workflow_run`.
- Todo texto externo passa por escape HTML; links só são emitidos para `https://github.com`.
- `handlers/notification.py` adiciona **severidade** (`low/info/high/critical`) e
  **botões inline** ("Abrir PR", "Ver repositório", "Ver execução" etc.).
- O worker (`worker.py`) consome a fila, envia via Bot API e trata retentativas
  (backoff exponencial + jitter; respeita `retry_after` em 429).

## 5. Persistência e garantias

- Tabela `webhook_events` (fila + histórico de deduplicação), com `status`,
  `attempts`, `lease_until`, `last_error`, `severity` e `buttons` (JSON).
- Semântica **at-least-once**; a Bot API não oferece idempotência em `sendMessage`.
- Retenção configurável para `sent`/`ignored`; `failed` fica até intervenção.
- Migração idempotente para bancos antigos (adiciona colunas `severity`/`buttons`).

## 6. Deploy e operação

- Compose: API em `127.0.0.1:8067`, worker sem porta (agora `8068` para métricas).
- Swarm: réplicas fixadas em `compute01`, volume SQLite local compartilhado
  (dependência: **API e worker no mesmo nó** — SQLite não é fila distribuída).
- Imagem roda como usuário não-root, filesystem somente leitura, `/tmp` em tmpfs.

## 7. Matriz de funcionalidades (roadmap × realidade)

| Módulo do roadmap | Estado | Observação |
| --- | --- | --- |
| 01 Gerenciamento de repositórios | **Parcial** | Allowlist única por env (`GITHUB_REPOSITORY`); sem cadastro múltiplo/persistido. |
| 02 Monitoramento de Pull Requests | **Existente** | Ciclo de vida principal coberto. |
| 03 Dependabot e dependências | **Parcial → entregue** | Detecção de PRs do Dependabot, pacote, versões, tipo patch/minor/major e sinalização de segurança. |
| 04 Análise de modificações | **Ausente** | Não classifica alterações por área. |
| 05 IA opcional | **Ausente** | Sem provedores; monitoramento não depende de IA (bom). |
| 06 Telegram Bot | **Parcial** | Alertas + botões inline; **sem comandos** (`/repos`, `/status` etc.). |
| 07 Dashboard Web | **Parcial → entregue** | Visão geral, lista/detalhe de eventos, API JSON e auth opcional (server-side Jinja2). |
| 08 Produção/estabilização | **Parcial → reforçado** | Observabilidade (métricas), CI e pre-commit adicionados nesta entrega. |

## 8. Riscos e dívida técnica priorizados

1. **SQLite como fila** limita escala horizontal (mantém-se, mas documentado).
2. **Sem comandos do bot** nem painel de gerenciamento (roadmap P1).
3. **Sem módulo de dependências/Dependabot** (roadmap P0/P1).
4. **Segredos** dependem do operador (env); sem rotação automatizada.
5. **Observabilidade** era mínima (só logs); agora há métricas Prometheus.

## 9. Escopo desta entrega (branch `develop`)

Foco em **fundação confiável** antes de interfaces amplas — coerente com o
"Princípio de evolução" do roadmap:

- Observabilidade: `/metrics` (API e worker), gauges da fila, log estruturado com
  `request_id`, middleware de segurança e correlação.
- Task 01 (entregue): este relatório de auditoria.
- Task 03 (entregue): detecção/formatação de PRs do Dependabot com classificação de versão.
- Task 04 (parcial): severidade de evento + botões inline persistidos e enviados.
- Task 05 (entregue): Dashboard Web server-rendered (Jinja2) com visão geral, lista
  filtrável/paginada de eventos, tela de detalhe, API JSON e autenticação HTTP Basic
  opcional. Layout responsivo e sem build de front-end.
- Task 08 (parcial): CI (lint + format + testes + build), pre-commit, `.env.example`,
  endurecimento de cabeçalhos, migração de schema e documentação.

**Não incluído** (próximas Tasks, ver seção 10): comandos do bot, IA, relatórios
periódicos, cadastro de múltiplos repositórios.

## 10. Próximas Tasks sugeridas (com critérios de aceite)

- **Task 03 — Dependabot/dependências**: parsear `pull_request` do Dependabot,
  extrair pacote/versões/ecossistema, classificar patch/minor/major e sinalizar
  segurança. *Aceite*: mensagem dedicada + teste de classificação.
- **Task 04b — Comandos do bot**: `/start /help /repos /status /activity`.
  *Aceite*: comandos respondem via Bot API com testes de handler.
- **Task 02b — Múltiplos repositórios**: substituir allowlist única por tabela
  `repositories`/`repository_settings`. *Aceite*: cadastro + filtro por repo.
- **Task 05 — Dashboard Web**: API de leitura + UI (Vite/React). *Aceite*: visão
  geral, PRs, dependências, atividades.
- **Task 06 — IA opcional**: interface de provedores desacoplada, execução em
  background, limites de tamanho/custo. *Aceite*: ligar/desligar sem afetar núcleo.

Cada Task deve manter: lint/format/testes verdes, logs estruturados, métricas e
migração de schema idempotente.
