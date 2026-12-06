# Implementation Plan: Assistente virtual do Residencial Aurora

**Branch**: `main` | **Date**: 2026-12-06 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-assistente-aurora/spec.md`

## Summary

API FastAPI em `localhost:8000` que expõe um assistente Google ADK 2.16.0: agente principal
`recepcao` com os especialistas `reservas` e `visitantes` em modo `task` e o especialista
`regulamento` como `AgentTool`, num `App` resumable com sessão persistida em SQLite. As cinco
garantias ficam no código: confirmação manual dentro das tools com *claim* atômico na API
(G1), apartamento lido do state da sessão e conferido com a tabela `sessoes`, sem parâmetro de
apartamento nas tools (G2), `SqliteSessionService` + dados em SQLite (G3), regulamento lido por
capítulo dentro de um `AgentTool` cuja sessão é descartada (G4) e índice único parcial
`(area, data) WHERE status='ativa'` (G5). A topologia e o mecanismo de retomada foram validados
por spikes com LLM falso, entre processos (ver [research.md](research.md)).

## Technical Context

**Language/Version**: Python 3.12+ (`requires-python = ">=3.12"`; desenvolvimento em 3.13)

**Primary Dependencies**: `google-adk==2.16.0` (fixada), `fastapi`, `uvicorn`, `python-dotenv`
(versões travadas no `uv.lock`)

**Storage**: SQLite — `.data/condominio.db` (reservas, visitantes, sessões↔apartamento,
confirmações, códigos emitidos) e `.data/sessoes.db` (`SqliteSessionService` do ADK)

**Testing**: fora de escopo do enunciado; validação pelo roteiro dos 15 passos do avaliador +
verificações extras (quickstart), com script no scratchpad

**Target Platform**: processo local (Windows/Linux/macOS), um worker uvicorn

**Project Type**: web-service (API JSON)

**Performance Goals**: não há metas de desempenho no enunciado; o fluxo do avaliador faz
"algumas dezenas" de chamadas ao modelo, e o limite real é a cota da chave Gemini

**Constraints**: contrato da API exato; `dados/` inalterado; nenhuma chave versionada; o
fluxo inteiro precisa caber na cota diária da chave

**Scale/Scope**: 6 apartamentos, 3 áreas, 4 agentes, 8 tools, 6 rotas

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Pré-design | Pós-design | Onde o design atende |
|---|---|---|---|
| I. Regra no código | ✅ | ✅ | Regras em tools + SQL + rotas; prompts só orientam (research R2, R6, R8) |
| II. Confirmação do sistema (G1) | ✅ | ✅ | `request_confirmation` na tool, só se taxa > 0 ou visitante; tabela `confirmacoes` + claim atômico ⇒ 409; ADK só recebe resposta de pendência válida (R2, R4) |
| III. Sessão = apartamento (G2) | ✅ | ✅ | state escrito só na criação; helper confere com `sessoes`; nenhuma tool com parâmetro de apartamento; saídas sem dados de terceiros (R8, contracts) |
| IV. Persistência (G3) | ✅ | ✅ | `SqliteSessionService` + `condominio.db`; retomada entre processos validada (R3, R5); `codigos_emitidos` nunca apagada (R10) |
| V. Regulamento sob demanda (G4) | ✅ | ✅ | Leitura por capítulo + `AgentTool` (sessão interna descartada); principal sem regulamento nas instruções (R7) |
| VI. Exclusividade na gravação (G5) | ✅ | ✅ | Índice único parcial; `IntegrityError` ⇒ recusa normal (R6, spike 3) |
| VII. Contrato exato | ✅ | ✅ | [contracts/api.md](contracts/api.md) |
| VIII. Dados imutáveis / sem segredos | ✅ | ✅ | `dados/` só lido; `.data/` e `.env` no `.gitignore`; `.env.example` sem valores |
| Restrições técnicas | ✅ | ✅ | ADK 2.16.0 exato, uv, Gemini configurável, FastAPI, SQLite sem serviço externo |

Nenhuma violação; Complexity Tracking vazio.

## Arquitetura

```text
Morador ──HTTP──▶ FastAPI (api.py)
                   │  POST /sessoes ............ valida apto, cria sessão ADK (state.apartamento) + linha em `sessoes`
                   │  POST .../mensagens ....... Runner.run_async(texto) ─┐
                   │  POST .../confirmacoes .... claim atômico em `confirmacoes` (409 se falhar)
                   │                             └▶ Runner.run_async(FunctionResponse adk_request_confirmation)
                   │  GET  .../eventos ......... SqliteSessionService.get_session
                   │  GET  /apartamentos/... ... SQL direto (sem modelo)
                   ▼
            Runner(App "aurora", resumable) ── SqliteSessionService (.data/sessoes.db)
                   │
            recepcao (principal, chat) ─ instrução curta, sem regulamento
             ├─ reservas   (sub_agent, mode=task)  tools: listar_minhas_reservas, verificar_disponibilidade,
             │                                           reservar_area*, cancelar_reserva
             ├─ visitantes (sub_agent, mode=task)  tools: listar_meus_visitantes, autorizar_visitante*
             └─ regulamento (AgentTool)            tools: listar_capitulos, ler_capitulo
                                                   (* = pede confirmação via tool_context)
                   │
            repositorio.py ── .data/condominio.db (UNIQUE parcial em reservas)
```

Fluxo da confirmação: tool chama `request_confirmation(payload=detalhes)` → ADK grava
`adk_request_confirmation` e pausa (resumable) → API registra a pendência e a devolve em
`confirmacoes_pendentes` → morador chama a rota → API faz o claim → envia `FunctionResponse`
→ Runner roteia para o especialista autor → tool reexecuta com `tool_confirmation` → grava (ou
recusa) → `finish_task` → principal responde.

## Project Structure

### Documentation (this feature)

```text
specs/001-assistente-aurora/
├── plan.md              # este arquivo
├── research.md          # decisões + evidências dos spikes
├── data-model.md        # tabelas, state e restauração
├── quickstart.md        # setup e roteiro de validação
├── contracts/api.md     # contrato HTTP + contrato das tools
├── checklists/requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
pyproject.toml            # google-adk==2.16.0; scripts aurora-api e aurora-restaurar
uv.lock
.env.example              # GOOGLE_API_KEY=, GOOGLE_GENAI_USE_VERTEXAI=FALSE, AURORA_MODELO=, ...
.gitignore                # + .data/
README.md                 # Arquitetura, Garantias, Como rodar (substitui o enunciado)
dados/                    # INALTERADO (fonte do estado inicial)
src/aurora/
├── __init__.py
├── config.py             # caminhos, variáveis de ambiente, modelos por agente
├── catalogo.py           # apartamentos e áreas (JSON → memória), resolução de área, validação de data
├── repositorio.py        # SQLite: schema, restauração, reservas (INSERT atômico), visitantes, sessões, confirmações
├── regulamento.py        # parser de dados/regulamento.md por capítulo
├── seguranca.py          # apartamento_da_sessao(tool_context) — Garantia 2
├── tools.py              # as 8 tools (reservas, visitantes, regulamento)
├── agentes.py            # recepcao, reservas, visitantes, regulamento; App resumable
├── runtime.py            # Runner + SqliteSessionService; executar turno; extrair pendências/resposta; lock por sessão
├── api.py                # FastAPI: 6 rotas do contrato
└── cli.py                # entrypoints: aurora-api (uvicorn :8000) e aurora-restaurar
```

**Structure Decision**: projeto único (`src/aurora`), pacote instalável pelo `uv sync` para expor
os dois comandos. A divisão em módulos segue as garantias, para que a seção Garantias do README
aponte um arquivo e um trecho por garantia (G1: `tools.py` + `runtime.py`/`repositorio.py`;
G2: `seguranca.py` + `tools.py`; G3: `runtime.py`; G4: `regulamento.py` + `agentes.py`;
G5: `repositorio.py`).

## Riscos e mitigação

| Risco | Mitigação |
|---|---|
| Modelo real se comporta diferente do LLM falso (não delega, chama `finish_task` cedo, pergunta demais) | Pausa resumable logo após a pendência; instruções objetivas com as datas no formato do pedido; validar com o modelo real em `adk web`/API antes do roteiro completo |
| Cota da chave (free tier: `gemini-3.5-flash-lite` 15 RPM / 500 RPD; `gemini-3.6-flash` só 20 RPD) | Default `gemini-3.5-flash-lite`; retry com backoff para 429/503 (`HttpRetryOptions`); medir chamadas por passo; override de modelo por agente |
| Modelo lite erra delegação ou termina a task cedo | Pausa resumable logo após a pendência; instruções curtas; validação com o modelo real antes do roteiro; override por agente |
| Resposta repetida ou fora de ordem quebra a sessão no ADK (`WorkflowInvariantError`) | Claim atômico na API antes de qualquer chamada ao ADK (R4) |
| Principal "vaza" dado alheio por conta própria | Ele não tem acesso a dados alheios: nenhuma tool devolve dados de outro apartamento |
| Lock do SQLite sob concorrência | WAL + `busy_timeout`; arquivos separados para sessões e dados; lock por sessão na API |

## Complexity Tracking

Sem violações a justificar.
