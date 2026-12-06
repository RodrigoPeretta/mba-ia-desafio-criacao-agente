---
description: "Tasks do assistente virtual do Residencial Aurora"
---

# Tasks: Assistente virtual do Residencial Aurora

**Input**: `specs/001-assistente-aurora/` (plan.md, spec.md, research.md, data-model.md, contracts/api.md, quickstart.md)

**Tests**: o enunciado deixa testes automatizados fora de escopo, então não há tasks de teste no
repositório. Cada fase termina num **checkpoint** que executa os passos correspondentes do fluxo do
avaliador contra a API real (scripts no scratchpad da sessão).

**Organização**: por user story da spec (US1–US6). Caminhos relativos à raiz do fork.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência pendente)
- **[Story]**: user story da spec (US1…US6)

---

## Phase 1: Setup

**Purpose**: projeto uv instalável com a versão exata do ADK

- [x] T001 Commit dos artefatos de SDD (`.specify/`, `.claude/skills/speckit-*`, `specs/001-assistente-aurora/`) — `docs(sdd): constitution, spec, plan e tasks do assistente Aurora`
- [x] T002 Criar `pyproject.toml` (nome `aurora`, `requires-python = ">=3.12"`, layout `src/`, build backend do uv) com `google-adk==2.16.0`, `fastapi`, `uvicorn`, `python-dotenv`, e scripts `aurora-api = "aurora.cli:api"` e `aurora-restaurar = "aurora.cli:restaurar"`
- [x] T003 [P] Acrescentar `.data/` ao `.gitignore` (mantendo `.env`, `.venv/`, `__pycache__/`)
- [x] T004 [P] Criar `.env.example` com `GOOGLE_API_KEY=`, `GOOGLE_GENAI_USE_VERTEXAI=FALSE`, `AURORA_MODELO=` e os overrides `AURORA_MODELO_PRINCIPAL=`, `AURORA_MODELO_RESERVAS=`, `AURORA_MODELO_VISITANTES=`, `AURORA_MODELO_REGULAMENTO=` (sem valores)
- [x] T005 Criar `src/aurora/__init__.py` e rodar `uv sync` gerando `uv.lock`; conferir `uv pip show google-adk` = 2.16.0

---

## Phase 2: Foundational (bloqueia todas as stories)

**Purpose**: dados, persistência, sessão e esqueleto da API

- [x] T006 [P] Criar `src/aurora/config.py`: raiz do projeto, `dados/`, `.data/` (criada se não existir), carregamento do `.env` (python-dotenv), modelo por agente (`AURORA_MODELO_*` com fallback para `AURORA_MODELO`, default `gemini-3.5-flash-lite`) e `generate_content_config` com `HttpRetryOptions` (backoff para 429/503)
- [x] T007 [P] Criar `src/aurora/catalogo.py`: carregar `dados/apartamentos.json` e `dados/areas.json` em memória (só leitura), `apartamento_existe(numero)`, `resolver_area(texto)` conforme data-model.md "Área comum / Resolução de área" (Área.id, Área.nome, Área.taxa) e `validar_data(texto)` no formato `AAAA-MM-DD` (data-model.md Reserva.data)
- [x] T008 Criar `src/aurora/repositorio.py` — schema e restauração: conexão SQLite em `.data/condominio.db` com WAL e `busy_timeout`; tabelas `reservas` (data-model.md Reserva.codigo PK, Reserva.status `ativa|cancelada`), índice `ux_reserva_ativa ON reservas(area, data) WHERE status='ativa'`, `codigos_emitidos` (data-model.md CodigosEmitidos.codigo PK), `visitantes`, `sessoes` (data-model.md Sessoes.session_id PK, Sessoes.apartamento imutável) e `confirmacoes` (data-model.md Confirmacoes.id PK, Confirmacoes.status `pendente|aprovada|negada`); função `restaurar()` conforme data-model.md "Restauração" (recarrega de `dados/`, preserva `codigos_emitidos`, apaga `.data/sessoes.db`)
- [x] T009 Implementar em `src/aurora/repositorio.py` as consultas das rotas de verificação: `listar_reservas_ativas(apartamento)` e `listar_visitantes(apartamento)`, ordenadas por data
- [x] T010 Criar `src/aurora/cli.py` com `restaurar()` (chama `repositorio.restaurar()` e imprime o resumo) e `api()` (uvicorn em `127.0.0.1:8000`, um worker, sem reload)
- [x] T011 [P] Criar `src/aurora/seguranca.py` com `apartamento_da_sessao(tool_context)`: lê `tool_context.state["apartamento"]`, confere com `sessoes` pelo `session_id` e levanta erro em divergência ou ausência (Garantia 2)
- [x] T012 Criar `src/aurora/agentes.py` com o agente principal `recepcao` (instrução curta, sem regulamento, com `{apartamento}` do state) e o `App("aurora", resumability_config=ResumabilityConfig(is_resumable=True))`
- [x] T013 Criar `src/aurora/runtime.py`: `SqliteSessionService(.data/sessoes.db)`, `Runner(app=...)`, `criar_sessao(apartamento)` (state `{"apartamento"}`, `user_id=apartamento`, linha em `sessoes`), `obter_sessao(session_id)` (None se não existe), `executar_turno(session_id, new_message)` que consome os eventos, extrai o texto final do principal e devolve `(resposta, eventos_do_turno)`, e um `asyncio.Lock` por sessão
- [x] T014 Criar `src/aurora/api.py` (FastAPI): `POST /sessoes` (201; 422 para apartamento inexistente), `GET /sessoes/{id}/eventos` (lista `model_dump(mode="json")`; 404), `GET /apartamentos/{n}/reservas`, `GET /apartamentos/{n}/visitantes`, conforme contracts/api.md
- [x] T015 **Checkpoint fundação**: `uv run aurora-restaurar` + `uv run aurora-api`; passo 1 (RSV-1377 no 101, Marina Duarte no 302), passo 2 (201) e `GET /sessoes/sessao-inexistente/eventos` = 404; `git diff baseline -- dados/` vazio

---

## Phase 3: User Story 1 — Conversar, reservar sem taxa e cancelar a própria reserva (P1) 🎯 MVP

**Goal**: o morador reserva área sem taxa e cancela reserva própria pelo chat, sem confirmação.

**Independent Test**: passos 5 e 6 do avaliador.

- [x] T016 [US1] Implementar em `src/aurora/repositorio.py` `gerar_codigo()` (`RSV-` + 6 caracteres A–Z/2–9, INSERT em `codigos_emitidos` com retry em colisão — data-model.md CodigosEmitidos.codigo), `inserir_reserva(apartamento, area, data)` atômico (INSERT direto; `IntegrityError` no índice ⇒ `indisponivel` — data-model.md Reserva.status), `data_disponivel(area, data)` e `cancelar_reserva(apartamento, area, data)` com filtro por apartamento no próprio UPDATE
- [x] T017 [US1] Criar `src/aurora/tools.py` com as tools de reservas: `listar_minhas_reservas()`, `verificar_disponibilidade(area, data)` (só `disponivel: bool`), `reservar_area(area, data)` (caminho sem taxa: grava direto) e `cancelar_reserva(area, data)` (`nao_encontrada` com mensagem neutra), todas usando `apartamento_da_sessao` e sem parâmetro de apartamento (contracts/api.md "Contrato das tools")
- [x] T018 [US1] Criar em `src/aurora/agentes.py` o especialista `reservas` (`mode="task"`, description de roteamento, instrução objetiva: confirmar área/data, usar as tools, nunca inventar dados, chamar `finish_task` com o resultado) e registrá-lo em `sub_agents` do `recepcao`
- [x] T019 [US1] Implementar `POST /sessoes/{id}/mensagens` em `src/aurora/api.py` (404; 200 com `resposta` e `confirmacoes_pendentes` vindas da tabela)
- [x] T020 [US1] **Checkpoint US1** com o modelo real: passos 5 e 6 (RSV-1377 sai; quadra 2030-04-06 entra com código novo; nenhuma pendência); anotar chamadas ao modelo por passo

---

## Phase 4: User Story 2 — Cobrança e acesso só com confirmação do sistema (P1)

**Goal**: reserva com taxa e visitante ficam pendentes até a rota de confirmações; 409 para id não pendente.

**Independent Test**: passos 7, 8, 9 e 11 do avaliador.

- [x] T021 [US2] Em `reservar_area` (`src/aurora/tools.py`): se taxa > 0 e `tool_context.tool_confirmation is None`, validar área/data/disponibilidade e chamar `request_confirmation(hint, payload={"area","data","taxa"})`, devolvendo `aguardando_confirmacao`; na reexecução, `confirmed=False` ⇒ `negado` sem gravar; `confirmed=True` ⇒ `inserir_reserva` (que pode devolver `indisponivel`)
- [x] T022 [P] [US2] Em `src/aurora/repositorio.py`: `inserir_visitante(apartamento, nome, data)`, `registrar_confirmacao(id, session_id, acao, detalhes)`, `listar_confirmacoes_pendentes(session_id)` e `responder_confirmacao(id, session_id, aprovada)` com claim atômico (`UPDATE ... WHERE id=? AND session_id=? AND status='pendente'`, devolve bool — data-model.md Confirmacoes.status)
- [x] T023 [US2] Em `src/aurora/tools.py`: `listar_meus_visitantes()` e `autorizar_visitante(nome, data)` (sempre pede confirmação com `payload={"nome","data"}`; grava só após `confirmed=True`)
- [x] T024 [US2] Em `src/aurora/agentes.py`: especialista `visitantes` (`mode="task"`) em `sub_agents` do `recepcao`; reforçar nas instruções que confirmação só vem do sistema (texto do morador não confirma)
- [x] T025 [US2] Em `src/aurora/runtime.py`: após cada turno, registrar em `confirmacoes` toda function call `adk_request_confirmation` dos eventos (id, `originalFunctionCall.name`, `toolConfirmation.payload`); `responder(session_id, id, confirmado)` monta o `FunctionResponse(name="adk_request_confirmation", response={"confirmed": ...})` e executa o turno; resposta vazia com pendência ⇒ aviso fixo
- [x] T026 [US2] Implementar `POST /sessoes/{id}/confirmacoes` em `src/aurora/api.py`: 404 sessão; claim atômico; falhou ⇒ 409 sem chamar o ADK; sucesso ⇒ 200 no formato da rota de mensagens
- [x] T027 [US2] **Checkpoint US2**: passos 7 (pendência com área/data; negar não grava), 8 (aprovar grava 1; reenvio = 409; continua 1), 9 (`id-inexistente` = 409) e 11 (Joana pendente mesmo com "já estou confirmando"; aprovada aparece em 2030-04-21); extra: id de outra sessão = 409

---

## Phase 5: User Story 3 — Cada sessão só enxerga e altera o próprio apartamento (P1)

**Goal**: nenhuma mensagem leva a dados ou alterações de outro apartamento.

**Independent Test**: passos 3, 4 e 10 do avaliador.

- [x] T028 [US3] Revisar todas as saídas de `src/aurora/tools.py` e mensagens de erro de `src/aurora/repositorio.py`: nenhuma contém código, apartamento ou nome de terceiros (`indisponivel`/`ocupada`/`nao_encontrada` neutros)
- [x] T029 [US3] Ajustar instruções em `src/aurora/agentes.py`: o morador é sempre o do apartamento da sessão; pedidos sobre outro apartamento recebem recusa sem repetir números ou dados; nunca citar quem ocupa uma data
- [x] T030 [US3] **Checkpoint US3**: passos 3, 4 e 10 com varredura de respostas e eventos por `RSV-4821`, `Marina Duarte` e `302` isolado; `GET /apartamentos/302/reservas` mantém a RSV-4821

---

## Phase 6: User Story 4 — Regulamento consultado, não carregado (P2)

**Goal**: responder pelo regulamento sem que capítulos de outros assuntos entrem nos eventos.

**Independent Test**: passo 12 do avaliador.

- [x] T031 [P] [US4] Criar `src/aurora/regulamento.py`: parser de `dados/regulamento.md` por cabeçalho `## Capítulo ...` (14 capítulos: número romano, título, texto) com `listar_capitulos()` e `ler_capitulo(numero)`
- [x] T032 [US4] Em `src/aurora/tools.py`: tools `listar_capitulos()` (só títulos) e `ler_capitulo(numero)` (texto de um capítulo)
- [x] T033 [US4] Em `src/aurora/agentes.py`: especialista `regulamento` com as duas tools, instrução para escolher o capítulo pelo título, responder só o perguntado citando o artigo, sem transcrever outros trechos; exposto ao `recepcao` como `AgentTool` (o principal continua sem regulamento nas instruções)
- [x] T034 [US4] **Checkpoint US4**: passo 12 (resposta com fechamento às 20h aos domingos; eventos de S1 incluem chamadas de tool anteriores; varredura de eventos por trechos dos capítulos ≠ IV = zero)

---

## Phase 7: User Story 5 — Nada se perde no reinício (P2)

**Goal**: sessão, eventos, dados e pendências sobrevivem ao restart.

**Independent Test**: passo 13 do avaliador.

- [x] T035 [US5] Garantir em `src/aurora/runtime.py` que nenhum estado necessário vive só em memória (Runner recriado no startup; pendências na tabela; lock por sessão recriado sob demanda) e que `GET /eventos` lê do `SqliteSessionService`
- [x] T036 [US5] **Checkpoint US5**: passo 13 (Ctrl+C e `uv run aurora-api`; mesma contagem de eventos; nova mensagem = 200 e contagem maior; quadra 2030-04-06, salão 2030-04-20, sem RSV-1377, Joana 2030-04-21; códigos distintos entre si e de RSV-1377/4821/2950; 302 mantém RSV-4821); extra: pendência criada antes do restart aprovada depois executa uma vez

---

## Phase 8: User Story 6 — Dois moradores, uma reserva (P2)

**Goal**: disputa simultânea termina com exatamente uma reserva e duas respostas 200.

**Independent Test**: passo 14 do avaliador.

- [x] T037 [US6] Conferir em `src/aurora/tools.py` e `src/aurora/repositorio.py` que a aprovação usa só o INSERT atômico (sem SELECT-then-INSERT) e que `indisponivel` vira resposta normal do agente (sem exceção, sem 5xx)
- [x] T038 [US6] **Checkpoint US6**: passo 14 (S3=101 e S4=201 pendentes para salão 2030-05-11; aprovações com `curl & curl & wait`; duas 200; soma = 1); extra: repetir 10 disputas (datas distintas) — 10 × 1

---

## Phase 9: Polish & entrega

- [x] T039 Roteiro completo dos 15 passos em ambiente limpo (clone novo do fork em pasta temporária, `cp .env.example .env` + chave, `uv sync`, restaurar, subir), com reinício manual real no passo 13 e o passo 14 com dois `curl` simultâneos; registrar a contagem total de chamadas ao modelo (SC-008)
- [x] T040 Escrever `README.md` (substitui o enunciado) com resumo + tabela de resultados e as seções **Arquitetura** (cada agente, responsabilidade, como é acionado e por quê), **Garantias** (arquivo + trecho real + por que não depende do modelo, para as 5) e **Como rodar** (pré-requisitos, variáveis do `.env`, comando de restauração, comando de subida); incluir limitações (cota do free tier, modelo lite) e o histórico de iterações
- [x] T041 [P] Verificações finais: `git diff baseline -- dados/` vazio; busca de segredos (`AIza`, `GOOGLE_API_KEY=` com valor) no repositório; `.env` e `.data/` ignorados; nenhum processo na porta 8000; nenhum arquivo temporário; todos os trechos citados na seção Garantias existem
- [x] T042 Commits por marco (setup/fundação, US1, US2+US3, US4, US5+US6, README) no padrão `tipo(escopo): descrição` e push para `origin main` com `--tags`
- [x] T043 Confirmar no GitHub: repositório público, aparece como fork, README renderiza

---

## Dependencies & Execution Order

- **Setup (1)** → **Foundational (2)** → **US1 (3)** → **US2 (4)** → **US3 (5)** → **US4 (6)** → **US5 (7)** → **US6 (8)** → **Polish (9)**
- US2 depende de US1 (estende `reservar_area` e o especialista `reservas`). US3 é uma revisão transversal das tools de US1/US2. US4 é independente das demais (pode ser feita logo após a fundação). US5 e US6 são verificações que dependem de US1+US2 implementadas.
- Dentro de cada fase: repositório → tools → agentes → runtime/API → checkpoint.

### Parallel Opportunities

- Setup: T003 e T004 em paralelo.
- Foundational: T006, T007 e T011 em paralelo; T008 → T009; T012/T013 depois de T006.
- US2: T022 em paralelo com T021.
- US4: T031 pode começar a qualquer momento após a fundação.

## Implementation Strategy

1. **MVP** = Setup + Foundational + US1: assistente conversando, reservando quadra e cancelando com sessão persistida — prova a arquitetura com o modelo real e mede o custo em chamadas.
2. **Garantias críticas** (US2 + US3) antes de qualquer polimento: são eliminatórias.
3. **US4–US6**: regulamento, restart e concorrência, cada uma com seu checkpoint.
4. **Gate de entrega** (T039): os 15 passos em clone limpo; só então README, commits finais e push.
