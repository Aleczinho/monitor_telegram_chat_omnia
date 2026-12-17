# GitHub Telegram Monitor

Serviço independente que recebe webhooks do GitHub e envia notificações de Pull Requests, reviews, comentários em PRs e execuções de workflow para um chat do Telegram.

O webhook é validado e gravado em uma fila persistente SQLite antes de a API responder. Um worker separado processa a fila e pode tentar novamente envios que falhem temporariamente. O projeto não depende do código-fonte do Chat Mia.

> Planejamento e situação atual das funcionalidades: veja [`docs/AUDIT.md`](docs/AUDIT.md) (auditoria da Task 01 do roadmap).

## Arquitetura

```text
GitHub
  │ HTTPS POST + HMAC SHA-256
  ▼
FastAPI ── valida assinatura, repositório, formato e X-GitHub-Delivery
  │ transação SQLite: registra a notificação antes de responder 202
  ▼
Fila persistente em SQLite ── deduplicação por delivery ID e controle de tentativas
  │
  ▼
Worker ── formata/envia mensagem HTML ── Telegram Bot API
```

O serviço é preparado para uma VM única e volume baixo/moderado. SQLite não é uma fila distribuída: mantenha o arquivo em disco local persistente e não escale os containers para hosts diferentes. O worker mantém o envio fora do caminho HTTP; Compose executa API e worker em processos separados, compartilhando o mesmo volume.

## Tecnologias

- Python 3.12 ou superior.
- FastAPI e Uvicorn para a API.
- Pydantic e pydantic-settings para validação e configuração.
- `aiosqlite` para operações SQLite assíncronas.
- `httpx` para a Telegram Bot API.
- pytest e Ruff para testes e qualidade.
- Docker Compose para execução em servidor.

As dependências e limites de versão estão em `pyproject.toml`.

## Eventos notificados

- `pull_request`: `opened`, `reopened`, `synchronize`, `ready_for_review`, `converted_to_draft`, `closed` e `edited` quando título ou descrição mudarem. Fechamento com `merged=true` é diferenciado de fechamento sem merge.
- `pull_request_review`: revisão submetida (`approved`, `changes_requested`, `commented`) ou descartada.
- `issue_comment`: somente comentários criados (`action=created`) em uma Issue que tenha o campo `pull_request`.
- `workflow_run`: `requested`, `in_progress` e `completed`, incluindo conclusões como `success`, `failure`, `cancelled`, `neutral`, `skipped`, `timed_out` e `action_required`.
- Tipos de evento e ações não suportados são registrados como `ignored`; não geram mensagem.
- `dependabot`: pull requests abertas pelo [Dependabot](https://dependabot.com) são reconhecidas
  pelo usuário bots ou rótulo *dependencies*. A mensagem destaca o pacote, as versões
  anterior → nova, o tipo de atualização (`major`/`minor`/`patch`) e, se for correção de
  segurança, a severidade é `critical`. As principais URLs continuam sendo validadas para
  `https://github.com` antes de virarem links.

Campos externos são escapados antes de compor HTML. Links só são emitidos para `https://github.com`. O texto dos comentários é limitado; o banco guarda o texto da notificação até o envio.

Cada notificação recebe uma **severidade** (`low`, `info`, `high`, `critical`) e **botões inline** opcionais ("Abrir PR", "Ver repositório", "Ver execução"), persistidos junto ao evento. Severidade: PR fechada sem merge e revisão com `changes_requested` são `high`; workflow `failure`/`timed_out` é `critical`; demais são `info`/`low`.

## Requisitos

- Python 3.12+ para execução local; a imagem de produção usa Python 3.12.
- Docker Engine e Docker Compose para execução em container.
- Um bot do Telegram e um webhook configurado no GitHub.

## Configuração do Telegram

1. Crie um bot com o `@BotFather` no Telegram e guarde o token em local seguro.
2. Adicione o bot ao grupo/canal de destino e conceda a ele permissão para enviar mensagens.
3. Obtenha o `chat_id` da conversa usando a API `getUpdates` depois de enviar uma mensagem ao bot, ou por uma ferramenta confiável de administração. Grupos normalmente usam um identificador negativo; não confunda o `chat_id` com o ID de tópico.
4. Em supergrupos com tópicos, configure `TELEGRAM_MESSAGE_THREAD_ID` com o ID do tópico. Deixe vazio se não for necessário.

O token aparece na URL usada pela Bot API. Não compartilhe essa URL, não a salve em documentação e não a deixe em histórico de shell ou logs. Se o token for exposto, revogue-o no BotFather e gere outro.

## Configuração do webhook GitHub

1. Gere um segredo aleatório forte e configure o mesmo valor em `GITHUB_WEBHOOK_SECRET` e no campo **Secret** do webhook no GitHub. Por exemplo, para gerar um valor localmente:

   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

2. No repositório, abra **Settings → Webhooks → Add webhook**.
3. Configure como **Payload URL** o endpoint público HTTPS terminado em `/webhooks/github`; escolha `application/json`.
4. Selecione os eventos `Pull requests`, `Pull request reviews`, `Issue comments` e `Workflow runs`.
5. Habilite a verificação de certificado SSL e salve. O serviço aceita somente o repositório definido em `GITHUB_REPOSITORY`.

A assinatura `X-Hub-Signature-256` é validada sobre o corpo original. Uma assinatura inválida recebe `401`. Entregas repetidas com o mesmo `X-GitHub-Delivery` ou com o mesmo corpo não criam novo item; o hash do corpo também evita replay com um delivery ID alterado. O serviço não registra o payload bruto.

## Variáveis de ambiente

Copie `.env.example` para `.env` e preencha os valores:

| Variável | Obrigatória | Descrição |
| --- | --- | --- |
| `APP_ENV` | Não | `development`, `production` ou `test`. |
| `APP_HOST` / `APP_PORT` | Não | Host e porta locais; padrões `0.0.0.0` e `8000`. |
| `GITHUB_WEBHOOK_SECRET` | Sim | Segredo HMAC compartilhado com o webhook GitHub. |
| `GITHUB_REPOSITORY` | Não | Allowlist `owner/repository`; padrão `healthdevio/projeto-itia-dois`. |
| `TELEGRAM_BOT_TOKEN` | Sim | Token do bot. |
| `TELEGRAM_CHAT_ID` | Sim | ID do chat de destino. |
| `TELEGRAM_MESSAGE_THREAD_ID` | Não | ID do tópico em um supergrupo. |
| `DATABASE_PATH` | Não | Arquivo SQLite; padrão `data/events.sqlite3`. |
| `LOG_LEVEL` | Não | `DEBUG`, `INFO`, `WARNING`, `ERROR` ou `CRITICAL`. |
| `WEBHOOK_MAX_BODY_BYTES` | Não | Limite de payload, padrão 1 MiB. |
| `WORKER_POLL_INTERVAL_SECONDS` | Não | Intervalo de consulta da fila. |
| `WORKER_LEASE_SECONDS` | Não | Tempo para recuperar um item preso após queda do worker. |
| `WORKER_MAX_ATTEMPTS` | Não | Tentativas máximas de envio. |
| `WORKER_RETRY_BASE_SECONDS` | Não | Base do backoff exponencial. |
| `DEDUP_RETENTION_DAYS` | Não | Retenção de entregas concluídas/ignoradas; padrão 90 dias. |
| `WORKER_HTTP_HOST` / `WORKER_HTTP_PORT` | Não | Habilita um servidor HTTP de observabilidade no worker (`/health`, `/health/ready`, `/metrics`). Vazio desabilita. |
| `DASHBOARD_ENABLED` | Não | Liga/desliga o Dashboard Web; padrão `true`. |
| `DASHBOARD_USERNAME` / `DASHBOARD_PASSWORD` | Não | Credenciais HTTP Basic do dashboard. Vazias = aberto. |
| `DASHBOARD_PAGE_SIZE` | Não | Itens por página na lista de eventos; padrão 25. |

As configurações obrigatórias são validadas na inicialização do processo correspondente: a API exige `GITHUB_WEBHOOK_SECRET`; o worker exige `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID`. Valores secretos são mascarados pelo tipo `SecretStr`. No Compose, cada serviço recebe apenas os segredos de que precisa. Nunca versione `.env`.

## Execução local

No PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
# Edite .env e preencha os segredos e IDs.
python -m app
```

Em outro terminal, no mesmo ambiente e pasta:

```powershell
python -m app.worker
```

A API fica na porta configurada. O worker é um processo independente; se ele parar, os eventos aceitos continuam persistidos no SQLite. Em ambiente local, use um túnel HTTPS confiável para testar webhooks reais e remova o túnel depois do uso.

## Testes e lint

Os testes usam payloads locais, SQLite temporário e `httpx.MockTransport`; não enviam mensagens reais nem exigem acesso ao GitHub.

```powershell
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

## Execução com Docker Compose

```powershell
Copy-Item .env.example .env
# Edite .env.
docker compose up -d --build
docker compose logs -f
```

O Compose mantém o SQLite em um volume nomeado e expõe a API somente em `127.0.0.1:8067`, adequada para um proxy reverso local. O worker não publica portas. A imagem roda como usuário não privilegiado, com filesystem raiz somente leitura e `/tmp` temporário.

Para parar sem remover o banco:

```powershell
docker compose down
```

Não use `docker compose down -v` se quiser preservar a fila e o histórico de deduplicação.

### Docker Swarm pelo Portainer

O arquivo `docker-stack.yml` é uma Stack Swarm para **Stacks → Add stack → Upload**. Ele foi modelado a partir da Stack do Chat Mia (`apps/docker/pw2c/docker-stack.yml`) e roda no **mesmo servidor/Swarm** daquele projeto: os serviços usam a rede overlay **externa** `projeto-itia-2_omnia_net` já criada pelo Chat Mia, então o webhook pode ser roteado pelo proxy do servidor sem criar uma rede paralela.

Convenções herdadas da Stack de referência:

- `deploy` completo (replicas, placement, `restart_policy`, `update_config`, `rollback_config`) por serviço.
- Rótulo de versão/imagem por variável (`MONITOR_IMAGE`), para deploy reprodutível em vez de depender só de `:latest`.
- `stop_grace_period` para drenar envios do worker sem perder itens (o que sobrar volta para a fila via lease).
- `logging` com `json-file` limitado (rotação de 10 MB × 3) e `resources.limits` de memória.

A API publica a porta `8067` em modo host; restrinja essa porta no firewall para que o acesso externo passe pelo proxy HTTPS. O volume SQLite é `local`, então API e worker ficam fixados no mesmo nó para compartilhar os dados (o worker acessa o mesmo arquivo, com WAL).

A stack usa a imagem pública publicada pelo workflow `.github/workflows/publish-container.yml`, que constrói para `linux/amd64` e `linux/arm64` e publica no GHCR.

1. Aguarde a execução do workflow **Publish container image** após o push ao GitHub.
2. Na página do pacote `monitor_telegram_chat_omnia` em **GitHub → Packages**, altere a visibilidade para **Public** para que os nós Swarm possam baixar a imagem sem credenciais.
3. No Portainer conectado ao manager Swarm, abra **Stacks → Add stack → Upload** e envie `docker-stack.yml`.
4. Em **Environment variables**, cole os valores de `.env.stack.example` e preencha `GITHUB_WEBHOOK_SECRET`, `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID`. Confira `MONITOR_NODE` (nó do Swarm), `MONITOR_API_PORT` e, se quiser travar a versão, `MONITOR_IMAGE` com uma tag `sha-*`.
5. Implante a Stack. O proxy HTTPS no host deve encaminhar para `127.0.0.1:8067`.

O valor de `MONITOR_NODE` deve corresponder exatamente a um nó do Swarm (`docker node ls`), e a porta publicada precisa estar livre nele. O arquivo `docker-compose.yml` continua sendo o caminho de execução local/Docker Compose; não o use como Stack Swarm.

### Atualização automática dos serviços Swarm

Após publicar a imagem de `main`, o job **Deploy to Portainer** solicita a atualização da API com a tag `sha-<7 primeiros caracteres do commit>`. Ele consulta `/health/ready` no domínio do monitor e só atualiza o worker quando a API responde com a revisão esperada em `X-Monitor-Revision`. A branch `develop` apenas publica imagens.

Configuração única para o ambiente atual:

1. No Portainer, em **Services**, abra o serviço da API e habilite **Service webhook**. Copie o link HTTPS sem acrescentar parâmetros. Salve a alteração no serviço, se solicitado. Repita no serviço do worker. Use os webhooks dos serviços individuais, não o webhook de Git da stack.
2. No GitHub, entre em **Settings → Environments** e crie ou abra `production`. Restrinja as branches de implantação a `main`. Em **Environment secrets**, salve cada URL completa como `PORTAINER_API_WEBHOOK` e `PORTAINER_WORKER_WEBHOOK`, respectivamente. Trate essas URLs como senhas. O runner precisa alcançar o Portainer via HTTPS com certificado válido.
3. Confirme que ambos os serviços usam o repositório de imagens `ghcr.io/aleczinho/monitor_telegram_chat_omnia`. O webhook troca a tag em execução. Ele não edita o YAML nem o valor de `MONITOR_IMAGE` salvo na stack. Se reimplantar a stack manualmente, evite uma tag antiga nessa variável.
4. Após o merge, acompanhe **Actions → Publish container image → Deploy to Portainer**. Se a imagem já tiver sido publicada sem os secrets, configure-os e execute **Run workflow** na `main`. Para recuperação, também é possível reexecutar o job com falha na revisão atual.

Se faltar um dos links, a publicação continua disponível e o job de deploy falha antes de chamar o Portainer. Se a API não ficar pronta, o worker permanece na versão anterior. Se o webhook do worker falhar, a API já pode estar atualizada. O aceite pelo Portainer não confirma a saúde do worker. Confira as tarefas em **Services**. Alterações no YAML ou nas variáveis da stack continuam exigindo atualização no Portainer.

## Implantação em Linux/Oracle Cloud

- Configure DNS e HTTPS em um proxy reverso (por exemplo, Nginx ou Caddy) apontando para `127.0.0.1:8067`.
- Na Security List/NSG e no firewall do host, permita entrada somente em `443` (e `80` apenas se necessário para emissão/renovação do certificado). Não publique a porta 8067 diretamente na internet nem exponha o arquivo SQLite.
- Permita saída HTTPS para a Telegram Bot API.
- Restrinja permissões do `.env`, proteja o volume Docker e faça backup periódico do banco. O banco contém notificações e pode incluir trechos de comentários de PR.
- Monitore os serviços da Stack no Portainer ou com `docker stack services NOME_DA_STACK`, `/health/ready`, o tamanho/idade dos itens pendentes e os logs JSON. A readiness verifica SQLite, não Telegram; uma falha no Telegram deve acumular fila, não derrubar a API.

## Endpoints

- `POST /webhooks/github`: valida assinatura, allowlist, formato e delivery ID; persiste o evento e responde `202`.
- `GET /health`: liveness simples.
- `GET /health/ready`: confirma que o SQLite está acessível.
- `GET /metrics`: métricas em formato Prometheus (contadores de webhooks/entregas e gauges da fila).
- `GET /` e `GET /dashboard*`: Dashboard Web (páginas HTML com visão geral e lista de eventos).
- `GET /api/overview`, `GET /api/events`, `GET /api/events/{delivery_id}`: API JSON consumida pelo dashboard.

O worker, quando `WORKER_HTTP_PORT` está definido, expõe `/health`, `/health/ready` e `/metrics` em porta própria (padrão do Compose: `8068`). Não há endpoints administrativos.

## Dashboard Web

O Dashboard é renderizado pelo próprio servidor (Jinja2) e também expõe uma API JSON, tudo em modo somente-leitura sobre a mesma fila persistida.

- **`/dashboard`** — visão geral com KPIs (repositórios, eventos hoje, alertas high/critical) e o gráfico de eventos dos últimos 14 dias.
- **`/dashboard/events`** — eventos com filtros (status, severidade, tipo, texto), ordenados do mais recente para o mais antigo e paginados.
- **`/dashboard/events/{id}`** — detalhe de um evento com a mensagem HTML final e os metadados (repositório, título, ação, botões).
- **`/api/overview`** e **`/api/events`** — endpoints JSON (respeitam `Accept: application/json`).

### Autenticação

Se `DASHBOARD_USERNAME` e `DASHBOARD_PASSWORD` forem configurados, o dashboard exige HTTP Basic; caso contrário permanece aberto (não recomendado em produção). O worker nunca expõe o dashboard.

- `DASHBOARD_ENABLED=false` desliga as rotas do dashboard (retorna `404`).
- `DASHBOARD_PAGE_SIZE` controla a paginação (padrão 25).

## Observabilidade

- Logs em JSON no stdout, com `request_id` por requisição (aceita `X-Request-Id` de um gateway) e tempo de resposta.
- `/metrics` (API e worker) expõe:
  - `webhook_accepted_total{event_type,status}`, `webhook_duplicated_total`, `webhook_errored_total`;
  - `telegram_delivery_sent_total{severity}`, `telegram_delivery_failed_total{status,error}`;
  - `queue_events{status}` e `queue_oldest_pending_age_seconds` (idade do item mais antigo ainda pendente — bom alerta de fila travada).
- Respostas incluem cabeçalhos de segurança (`X-Content-Type-Options`, `X-Frame-Options`, `Content-Security-Policy`, `Referrer-Policy`).

## Qualidade e CI

- `python -m pytest`, `python -m ruff check .` e `python -m ruff format --check .` são os portões.
- O workflow `.github/workflows/ci.yml` executa lint, formatação e testes em um único job com Python 3.12, a mesma versão do Dockerfile. Ele roda em pull requests para `main` ou `develop` e também pode ser iniciado manualmente. O build da imagem fica no workflow de publicação.
- Opcional: `pre-commit install` para rodar Ruff e checagens básicas antes de cada commit (`.pre-commit-config.yaml`).
- A publicação de imagem (`.github/workflows/publish-container.yml`) gera a tag `latest` a partir de `main` e a tag `develop` a partir de `develop`.

## Entrega, retries e limitações

- A API confirma somente depois da persistência. Se o banco não estiver disponível, retorna `503` para permitir nova tentativa do GitHub.
- O worker aplica backoff exponencial com jitter; em `429`, respeita `retry_after`. Erros permanentes ou após o limite ficam como `failed` para investigação manual.
- A fila oferece entrega **pelo menos uma vez**, não exatamente uma vez. Se o Telegram aceitar uma mensagem e a resposta se perder, uma nova tentativa pode gerar duplicata; a Bot API não fornece chave de idempotência para `sendMessage`.
- Entregas `sent` e `ignored` são removidas depois do período de retenção configurado. Registros `failed` são mantidos até intervenção.
- SQLite atende uma VM e volume limitado. Para múltiplas VMs ou alta concorrência, migre para um banco/fila distribuídos antes de escalar.
- O serviço não é considerado integrado até configurar credenciais, publicar o endpoint HTTPS e validar a entrega de um webhook real.
