# Research: Assistente virtual do Residencial Aurora

**Data**: 2026-12-06 · **Método**: leitura do código-fonte do `google-adk==2.16.0` instalado num
ambiente de rascunho + **spikes com um LLM falso roteirizado** (subclasse de `BaseLlm` que devolve
chamadas de tool pré-definidas). O LLM falso torna os testes determinísticos e sem custo de cota,
e isola o que é comportamento do ADK do que é comportamento do modelo. Os spikes ficam fora do
repositório (scratchpad da sessão).

---

## R1. Versão do Google ADK

- **Decisão**: `google-adk==2.16.0` (última da série 2 no PyPI em 2026-12-06; `requires_python >= 3.11`).
- **Justificativa**: o enunciado exige série 2, ≥ 2.2.0, versão exata fixada. Todos os spikes
  abaixo foram executados nessa versão, então o comportamento documentado aqui é o da versão
  entregue. O enunciado avisa que a escolha do agente na retomada mudou entre 2.2.0 e 2.9.1;
  fixar a versão testada elimina esse risco.
- **Alternativas**: 2.2.0 (a do curso) — descartada porque os spikes foram feitos na 2.16.0 e o
  ADK teve mudanças relevantes de roteamento desde então; trocar exigiria repetir os spikes.

## R2. Como um cliente responde a uma confirmação pendente (Garantia 1)

- **Achado no código** (`flows/llm_flows/tools/_functions.py::generate_request_confirmation_event`
  e `flows/llm_flows/tools/_confirmation.py`):
  1. Quando a tool chama `tool_context.request_confirmation(hint, payload)`, o ADK grava um evento
     com uma function call sintética `adk_request_confirmation` (id próprio, marcado como
     `long_running`), cujos args trazem `originalFunctionCall` e `toolConfirmation` (hint + payload).
  2. O cliente responde enviando como `new_message` uma mensagem `role=user` com um
     `FunctionResponse(id=<id do adk_request_confirmation>, name="adk_request_confirmation",
     response={"confirmed": true|false})` — é exatamente o que o `adk run` faz em `cli/cli.py`.
  3. O `_RequestConfirmationLlmRequestProcessor` lê essa resposta, valida que a function call
     original existe no histórico, que a tool exige confirmação e que **os argumentos são
     idênticos aos do histórico**, e reexecuta a tool com `tool_context.tool_confirmation`
     preenchido.
  4. **Armadilha confirmada no código**: o processor ignora pedidos de confirmação cujo autor não
     é o agente ativo (`if event.author != agent.name: continue`). Se o Runner rotear a resposta
     para outro agente, nada executa e nenhum erro aparece — é a "armadilha silenciosa" do
     enunciado.
- **Decisão**: confirmação **manual dentro da tool** (`tool_context.request_confirmation` com
  `payload` com os detalhes normalizados pelo código), e não `require_confirmation=True`. Assim a
  própria tool decide pedir confirmação só quando a área tem taxa > 0, depois de validar a área,
  a data e a disponibilidade. Os `detalhes` expostos na API vêm do `payload` gerado pelo código, não
  dos argumentos crus do modelo.
- **Alternativas**: `FunctionTool(require_confirmation=callable)` — funciona para a regra de taxa,
  mas a mensagem é genérica e a checagem acontece antes de validar disponibilidade; descartada.
  Confirmação 100% própria (pendência numa tabela e execução direta pela rota, sem o ADK) —
  descartada porque o enunciado pede explicitamente o mecanismo de confirmação de tools do ADK e
  os eventos da sessão devem mostrar a chamada de tool.

## R3. Topologia dos agentes e roteamento da retomada

Spike 1: o mesmo fluxo (pedir → **novo processo** → aprovar) em 4 topologias, todas com
`SqliteSessionService`:

| Topologia | Pendência criada | Aprovação após restart executa a tool | Chamadas ao modelo após a pendência |
|---|---|---|---|
| especialista `chat` (transfer) | ✅ | ✅ | +1 (o especialista "comenta" a pendência) |
| especialista `task` | ✅ | ✅ | +1 |
| `chat` + `ResumabilityConfig(is_resumable=True)` | ✅ | ✅ | **0** (pausa imediata) |
| **`task` + resumable** | ✅ | ✅ | **0** |

Spike 2, na topologia `task` + resumable, cada passo num processo novo: negar (nada gravado) →
pedir de novo → aprovar (1 gravação) → visitante pedir/aprovar (1 gravação) → regulamento via
`AgentTool` → mensagem comum. Tudo funcionou.

- **Decisão**: agente principal `recepcao` (modo `chat`, raiz) com os especialistas
  `reservas` e `visitantes` em **`mode="task"`** e o especialista `regulamento` como
  **`AgentTool`**; `App` com `ResumabilityConfig(is_resumable=True)`.
- **Justificativa**:
  - `task`: o controle da conversa nunca sai do principal (política de atendimento centralizada,
    como na versão final do curso), mas o especialista pode perguntar ao morador e usar tool
    confirmation. O retorno ao principal é automático (`finish_task`).
  - resumable: a invocação pausa logo após a pendência, sem nova chamada ao modelo. Isso remove o
    risco, apontado no curso, de o especialista em `task` chamar `finish_task` prematuramente
    enquanto a confirmação está pendente, e economiza cota.
  - A resposta da confirmação é roteada pelo `_agent_router.find_agent_to_run` para o autor da
    function call (`ROUTE_TO_AUTHOR`), que é o especialista — o agente certo.
- **Alternativas**: especialistas `chat` (transfer) — funcionam, mas o controle fica com o
  especialista e um pedido de outro assunto depende de nova transferência (roteamento mais frágil
  com o modelo real); `single_turn` — não pode usar tool confirmation (curso e código:
  `DELEGATED_TASK_MODES` sem ponto de parada próprio); bloqueios `disallow_transfer_*` —
  desnecessários com `task`.

## R4. Reenvio de uma confirmação já respondida e mensagem com pendência aberta

- **Achado (spike 2)**: reenviar ao ADK o mesmo `FunctionResponse` já consumido **não reexecuta a
  tool**, mas desencadeou uma nova invocação e, em seguida, **toda mensagem da sessão passou a
  falhar** com `WorkflowInvariantError: Replay divergence detected`. A sessão fica inutilizável.
- **Achado (spike 2b)**: enviar texto ("já confirmei, pode reservar") com a pendência aberta não
  produz eventos nem executa nada; a pendência continua válida, a aprovação posterior funciona e
  a sessão segue saudável.
- **Decisão**: a API **nunca** repassa ao ADK uma resposta que não corresponda a uma pendência
  aberta daquela sessão. Uma tabela própria `confirmacoes` registra cada pendência (id = id do
  `adk_request_confirmation`), e a rota faz um *claim* atômico
  (`UPDATE ... SET status=? WHERE id=? AND session_id=? AND status='pendente'`). Se nenhuma linha
  for afetada, a resposta é 409 e nada é executado. Isso garante "executa uma única vez" mesmo com
  reenvio sequencial, e protege a sessão. Mensagem de texto com pendência aberta é repassada
  normalmente; se o modelo não devolver texto, a API preenche `resposta` com um aviso fixo de que
  há confirmação pendente.
- **Alternativas**: confiar na deduplicação do ADK — descartada pelo achado acima; derivar as
  pendências só dos eventos da sessão — não oferece operação atômica de "responder uma vez".

## R5. Persistência de sessão (Garantia 3)

- **Decisão**: `SqliteSessionService("<raiz>/.data/sessoes.db")`, como no curso; dados do
  condomínio num segundo arquivo SQLite (`.data/condominio.db`).
- **Justificativa**: o spike 1 confirmou a retomada da confirmação entre processos com SQLite
  (a dica do enunciado diz o mesmo). Arquivos separados evitam disputa de lock entre a escrita de
  eventos do ADK e a escrita de reservas. Nenhum serviço externo é necessário.
- **Alternativas**: `DatabaseSessionService` com Postgres em container — exigiria Docker e um
  comando extra para o avaliador, sem ganho para o requisito.

## R6. Exclusividade da reserva no instante da gravação (Garantia 5)

- **Decisão**: índice único parcial
  `CREATE UNIQUE INDEX ux_reserva_ativa ON reservas(area, data) WHERE status = 'ativa'`; a tool
  faz o `INSERT` direto e trata `sqlite3.IntegrityError` como "data indisponível" (resposta
  normal). Conexões com `journal_mode=WAL` e `busy_timeout`.
- **Justificativa**: a unicidade é imposta pelo banco de forma atômica no momento da escrita; a
  conferência de disponibilidade antes do pedido de confirmação serve só para a experiência do
  usuário. O índice parcial permite que uma reserva cancelada não bloqueie a data.
- **Evidência (spike 3)**: 10 rodadas de duas aprovações simultâneas (`asyncio.gather`, sessões do
  101 e do 201) → as 10 terminaram com exatamente 1 reserva ativa; o vencedor alternou entre os
  apartamentos; nenhuma exceção.
- **Alternativas**: lock em memória (`asyncio.Lock`) — não vale entre processos e não está "no
  instante da gravação"; `SELECT` + `INSERT` numa transação comum — sujeito a corrida sem
  `BEGIN IMMEDIATE`; descartadas.

## R7. Regulamento consultado, não carregado (Garantia 4)

- **Achado no código** (`tools/agent_tool.py`): o `AgentTool` executa o agente interno num
  `Runner` próprio com `InMemorySessionService` — os eventos internos (incluindo o retorno da tool
  que lê o capítulo) **não entram na sessão principal**; só o pedido e a resposta final do
  especialista viram eventos.
- **Evidência (spike 2b)**: após uma consulta via `AgentTool`, a sessão tinha 5 eventos e o texto
  do capítulo não aparecia em nenhum deles.
- **Decisão**: `dados/regulamento.md` é dividido por capítulo (cabeçalhos `## Capítulo ...`, 14
  capítulos). O especialista `regulamento` tem duas tools: `listar_capitulos()` (só títulos) e
  `ler_capitulo(numero)` (texto de um capítulo). Ele é exposto ao principal como `AgentTool`, e
  sua instrução manda responder só o que foi perguntado, citando o artigo. O principal não recebe
  o regulamento nas instruções.
- **Justificativa**: duas camadas — (1) a leitura é por capítulo, então mesmo o contexto interno
  só contém o assunto escolhido; (2) o `AgentTool` descarta esse contexto, e na sessão principal
  fica apenas a resposta. A pergunta da piscina cai no Capítulo IV (Art. 22, II: domingos das 9h
  às 20h); "piscina" não aparece em nenhum outro capítulo.
- **Alternativas**: especialista em `single_turn` — roda na sessão principal, então o capítulo
  lido viraria evento (aceitável por capítulo, mas sem margem); busca semântica/RAG — exagero
  para 14 capítulos com títulos temáticos.

## R8. Apartamento preso à sessão (Garantia 2)

- **Decisão**: na criação da sessão, a API (código, não o modelo) valida o apartamento contra
  `dados/apartamentos.json`, cria a sessão do ADK com `state={"apartamento": "101"}` e
  `user_id="101"`, e grava `(session_id, apartamento)` na tabela `sessoes`. As tools obtêm o
  apartamento por um helper único que lê `tool_context.state["apartamento"]` e confere com a
  tabela `sessoes` pelo `session_id`; divergência = erro. **Nenhuma tool tem parâmetro de
  apartamento.** Nenhuma tool escreve essa chave no state.
- **Saídas das tools**: listagens filtradas pelo apartamento da sessão; disponibilidade devolve
  só `livre`/`ocupada`; cancelamento procura só entre as reservas do próprio apartamento e, se não
  achar, responde "você não tem reserva ativa nessa área e data" (não revela que existe reserva de
  outro); conflito na gravação responde "data indisponível". Como tudo que a tool devolve vira
  evento, isso impede que RSV-4821, "302" ou "Marina Duarte" entrem na sessão.
- **Alternativas**: instruir o modelo a não revelar — descartada (princípio I); tool com
  parâmetro `apartamento` validado — desnecessária e aumenta a superfície.

## R9. Modelos Gemini

- **Fonte**: documentação oficial (ai.google.dev → aistudio.google.com/docs/models), consultada
  em 2026-12-06. Estáveis de texto: `gemini-3.8-flash`, `gemini-3.6-flash`,
  `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`; família 4 (`gemini-4-hydrogen`, `-neon`,
  `-carbon`) sem selo de estabilidade; `gemini-2.5-flash` descontinuado (roteado para
  `gemini-3.5-flash-lite`). A página de rate limits não publica números por modelo do free tier:
  eles estão em aistudio.google.com/rate-limit, por projeto.
- **Limites reais do projeto do Rodrigo** (aistudio.google.com/rate-limit, free tier, 2026-12-06):

  | Modelo | RPM | TPM | RPD |
  |---|---|---|---|
  | `gemini-3.6-flash` | 5 | 250K | **20** |
  | `gemini-3.5-flash-lite` | 15 | 250K | **500** |
  | `gemini-3.8-flash` | não aparece na lista (sem cota no free tier) | | |

- **Decisão**: modelo configurável por variável de ambiente, com um default para todos os agentes
  (`AURORA_MODELO`) e overrides opcionais por agente (`AURORA_MODELO_PRINCIPAL`,
  `AURORA_MODELO_RESERVAS`, `AURORA_MODELO_VISITANTES`, `AURORA_MODELO_REGULAMENTO`).
  Default: **`gemini-3.5-flash-lite`**. O `gemini-3.6-flash` tem 20 RPD, o que não cobre nem uma
  execução do fluxo do avaliador ("algumas dezenas" de chamadas); o lite tem 500 RPD, o que
  permite várias execuções completas por dia.
- **Risco aceito e mitigação**: o curso mostrou modelos lite falhando em transferências e em
  `task` (término prematuro). Mitigações: (1) a pausa resumable elimina a chamada ao modelo
  logo após a pendência, que é onde o término prematuro acontecia; (2) instruções curtas e
  objetivas por agente; (3) validação com o modelo real antes do roteiro completo; (4) se o lite
  falhar em algum ponto, um override por agente permite usar um modelo melhor só ali.
- **RPM**: 15 RPM pode estourar em rajadas (uma mensagem gera de 3 a 6 chamadas em poucos
  segundos). Mitigação: retry com backoff exponencial para HTTP 429/503 via
  `types.HttpRetryOptions` no `generate_content_config` de cada agente.
- **Variáveis**: `GOOGLE_API_KEY` (lida pelo `google-genai`), `GOOGLE_GENAI_USE_VERTEXAI=FALSE`.

## R10. API, comandos e organização

- **FastAPI** (como no curso) + **uvicorn** na porta 8000; um único `Runner` criado no startup.
- **Lock por sessão** (`asyncio.Lock` por `session_id`) serializa execuções da mesma sessão,
  evitando eventos intercalados; sessões diferentes rodam em paralelo (necessário no passo 14).
- **Comandos** expostos como scripts do projeto em `pyproject.toml`: `uv run aurora-restaurar`
  (recria `condominio.db` a partir de `dados/` e apaga `sessoes.db`; os códigos já emitidos ficam
  numa tabela que a restauração não apaga) e `uv run aurora-api` (sobe a API).
- **Códigos de reserva**: `RSV-` + 6 caracteres aleatórios (A–Z, 2–9), gravados numa tabela
  `codigos_emitidos` com chave primária — colisão é rejeitada pelo banco e o gerador tenta de novo.
  A tabela é semeada com os códigos de `dados/reservas.json` e nunca é apagada, então nenhum código
  se repete, nem de reserva cancelada.
- **Eventos**: `GET /sessoes/{id}/eventos` devolve `session.events` serializados com
  `model_dump(mode="json")`, em ordem.
