# Regra é regra: o assistente virtual do Residencial Aurora

Assistente de condomínio construído com **Google ADK 2.16.0** e exposto por uma **API FastAPI** em
`http://localhost:8000`. Pelo chat, o morador reserva o salão de festas, a churrasqueira e a quadra,
cancela as próprias reservas, autoriza visitantes e tira dúvidas sobre o regulamento.

A ideia que guia o projeto: **o modelo decide o caminho, o código decide o que é permitido.** O LLM
conduz a conversa e escolhe qual tool chamar. As cinco garantias ficam nas tools, no banco e nas rotas,
e nenhuma depende do que o modelo decide ou do que o morador escreve.

| Item | Resultado |
|---|---|
| Fluxo do avaliador, passos 1 a 14, em **clone limpo** do fork, com reinício real da API no passo 13 | **44/44 verificações OK** ([saída completa](docs/evidencias/fluxo-avaliador.txt)) |
| Passo 15 (verificações no repositório) | ADK fixado em `2.16.0`, `dados/` idêntico ao upstream, nenhuma chave versionada, 1 agente principal + 3 especialistas, nenhuma tool com parâmetro de apartamento |
| Disputa simultânea (101 × 201, salão de festas, mesma data), repetida 10 vezes | **10/10** com exatamente 1 reserva e duas respostas 200; 5 vitórias para cada lado ([saída](docs/evidencias/disputas-concorrentes.txt)) |
| Chamadas ao modelo no fluxo completo do avaliador | **46** (`gemini-3.5-flash-lite`) |
| Erros 5xx durante o fluxo | **0** (os 429 do limite por minuto do free tier são absorvidos pelo retry) |

Versões fixadas: `google-adk==2.16.0`; as demais dependências estão travadas no `uv.lock`. Os
arquivos de `dados/` não foram alterados.

---

## Arquitetura

```text
Morador ──HTTP──▶ FastAPI (src/aurora/api.py)
                    │ POST /sessoes .............. valida o apartamento e cria a sessão (state.apartamento)
                    │ POST .../mensagens ......... Runner.run_async(texto)
                    │ POST .../confirmacoes ...... claim atômico da pendência (409 se falhar)
                    │                              └▶ Runner.run_async(FunctionResponse adk_request_confirmation)
                    │ GET  .../eventos ........... SqliteSessionService.get_session
                    │ GET  /apartamentos/... ..... SQL direto, sem passar pelo modelo
                    ▼
            Runner(App "aurora", resumable, plugin contador) ── SqliteSessionService (.data/sessoes.db)
                    │
            recepcao  (agente principal)
             ├─ reservas     sub-agente, mode="task"   listar_minhas_reservas, verificar_disponibilidade,
             │                                         reservar_area*, cancelar_reserva
             ├─ visitantes   sub-agente, mode="task"   listar_meus_visitantes, autorizar_visitante*
             └─ regulamento  AgentTool                 listar_capitulos, ler_capitulo
                                                       (* = pede confirmação via tool_context)
                    │
            src/aurora/repositorio.py ── .data/condominio.db (índice único parcial em reservas)
```

| Agente | Responsabilidade | Como é acionado | Por quê |
|---|---|---|---|
| `recepcao` | Conversa com o morador, entende o pedido e decide quem atende. Não tem tools de dados nem o regulamento nas instruções. | Raiz do `App`; recebe toda mensagem. | Concentra a política de atendimento (tom, o que dizer quando algo fica pendente) num só lugar. As instruções curtas mantêm cada chamada barata. |
| `reservas` | Reservar, cancelar, listar as reservas do morador e consultar se uma data está livre. | Sub-agente em **`mode="task"`**: a recepção o chama como uma tool; ele executa e devolve o resultado com `finish_task`. | Em `task`, o controle da conversa **nunca sai** da recepção, mas o especialista ainda pode perguntar algo ao morador e usar **tool confirmation**, que exige um ponto de parada na sessão (o `single_turn` não tem esse ponto). Com transferências bloqueadas (`disallow_transfer_to_parent/peers`), ele só enxerga as próprias tools. |
| `visitantes` | Autorizar a entrada de visitantes e listar os visitantes do morador. | Sub-agente em `mode="task"`. | Mesmos motivos; a liberação de acesso também passa por confirmação. |
| `regulamento` | Responder dúvidas sobre o regulamento, lendo um capítulo por vez. | **`AgentTool`** na recepção. | O `AgentTool` roda o agente numa sessão própria em memória, **descartada** ao final. O capítulo lido nunca entra na sessão do morador; só a resposta curta volta como evento (Garantia 4). |

**Retomada da confirmação:** o `App` usa `ResumabilityConfig(is_resumable=True)`. Quando uma tool
pede confirmação, a invocação **pausa na hora**, sem nova chamada ao modelo. Quando a resposta chega
pela rota de confirmações, o Runner a entrega ao **agente que fez o pedido** (o especialista) e a tool
é reexecutada com `tool_context.tool_confirmation` preenchido. Essa topologia foi escolhida depois de
testar quatro combinações (especialistas `chat` ou `task`, com e sem retomada) com sessão SQLite e com
o processo reiniciado entre o pedido e a aprovação.

**Observabilidade:** o plugin [`ContadorDeChamadas`](src/aurora/observabilidade.py) registra no log
cada chamada ao modelo (agente e tokens). Foi ele que mediu as 46 chamadas do fluxo do avaliador.

### Estrutura

```text
src/aurora/
├── config.py          caminhos, .env, modelo por agente, retry com backoff (429/5xx)
├── catalogo.py        apartamentos e áreas (somente leitura), resolução de área, validação de data
├── repositorio.py     SQLite: schema, restauração, reservas, visitantes, sessões, confirmações
├── regulamento.py     dados/regulamento.md dividido por capítulo
├── seguranca.py       apartamento_da_sessao(tool_context)
├── tools.py           as 8 tools
├── agentes.py         recepcao, reservas, visitantes, regulamento e o App
├── observabilidade.py plugin que conta as chamadas ao modelo
├── runtime.py         Runner + SqliteSessionService, execução de turnos, registro de pendências
├── api.py             as 6 rotas do contrato
└── cli.py             comandos aurora-api e aurora-restaurar
```

---

## Garantias

### 1. Cobrança ou acesso só com confirmação do sistema

**Onde:** [src/aurora/tools.py:93-115](src/aurora/tools.py#L93-L115) (`reservar_area`),
[src/aurora/tools.py:187-198](src/aurora/tools.py#L187-L198) (`autorizar_visitante`),
[src/aurora/repositorio.py:228-239](src/aurora/repositorio.py#L228-L239) e
[src/aurora/runtime.py:91-100](src/aurora/runtime.py#L91-L100).

A própria tool decide, pela taxa da área no banco, se a ação gera cobrança. Se gerar, ela pede
confirmação ao ADK e devolve "aguardando". Só grava quando é reexecutada com a confirmação aprovada:

```python
# src/aurora/tools.py
    if confirmacao is None:
        ...
        if taxa > 0:
            # Garantia 1: ação com cobrança fica pendente até a rota de confirmações.
            tool_context.request_confirmation(
                hint=f"Confirmar a reserva de {nome} em {data_ok}, com taxa de R$ {taxa:.2f}?",
                payload={"area": info["id"], "data": data_ok, "taxa": taxa},
            )
            return {"status": "aguardando_confirmacao", ...}
    elif not confirmacao.confirmed:
        return {"status": "negado", ...}
```

A API registra cada `adk_request_confirmation` numa tabela `confirmacoes`, e é essa tabela que aparece
em `confirmacoes_pendentes`. A rota de confirmações faz um **claim atômico** antes de qualquer
chamada ao ADK:

```python
# src/aurora/repositorio.py
        cursor = con.execute(
            "UPDATE confirmacoes SET status = ?, respondida_em = ?"
            " WHERE id = ? AND session_id = ? AND status = 'pendente'",
            ("aprovada" if aprovada else "negada", _agora(), id_, session_id),
        )
    return cursor.rowcount == 1
```

```python
# src/aurora/runtime.py
    if not repositorio.responder_confirmacao(confirmacao_id, session_id, confirmado):
        return None   # a rota devolve 409
    resposta = types.FunctionResponse(id=confirmacao_id, name=CONFIRMACAO, response={"confirmed": confirmado})
```

**Por que não depende do modelo:** a confirmação é um `FunctionResponse` estruturado que só a rota
monta; texto na conversa ("já estou confirmando aqui") nunca vira confirmação. A decisão de pedir
confirmação é da tool, com base na taxa do banco, não do modelo. O `UPDATE ... WHERE status='pendente'`
só funciona uma vez por id e só na sessão dona, então um id repetido, inventado ou de outra sessão
recebe 409 **sem chegar ao Runner**. Isso importa: nos testes, reenviar ao ADK uma resposta já
consumida deixava a sessão inutilizável (`WorkflowInvariantError`), e a guarda na API impede esse caso.

### 2. Cada sessão pertence a um apartamento

**Onde:** [src/aurora/runtime.py:39-45](src/aurora/runtime.py#L39-L45) (criação da sessão),
[src/aurora/seguranca.py:14-26](src/aurora/seguranca.py#L14-L26) e as tools em
[src/aurora/tools.py](src/aurora/tools.py).

O apartamento é escrito **uma única vez**, pela API, no state da sessão e na tabela `sessoes`:

```python
# src/aurora/runtime.py
    sessao = await session_service.create_session(
        app_name=APP_NAME, user_id=apartamento, state={"apartamento": apartamento}
    )
    repositorio.registrar_sessao(sessao.id, apartamento)
```

Toda tool obtém o apartamento por um único helper, que confere as duas fontes:

```python
# src/aurora/seguranca.py
    do_state = tool_context.state.get("apartamento")
    do_registro = repositorio.apartamento_da_sessao(tool_context.session.id)
    if not do_state or not do_registro or do_state != do_registro:
        raise SessaoInvalida("Sessão sem apartamento válido.")
    return do_registro
```

**Por que não depende do modelo:** **nenhuma tool tem parâmetro de apartamento**, então não existe
valor escolhido pelo modelo para validar (assinaturas: `reservar_area(area, data)`,
`cancelar_reserva(area, data)`, `autorizar_visitante(nome, data)`, `listar_minhas_reservas()`...). O
filtro por apartamento está no próprio SQL (`... WHERE apartamento = ? AND ...`). As saídas das tools
nunca trazem dados de terceiros: `verificar_disponibilidade` devolve só `disponivel: true/false`, e
cancelar uma reserva alheia devolve "Você não tem reserva ativa de ... nessa data", a mesma resposta de
quando não existe reserva nenhuma. Como tudo o que uma tool devolve vira evento, RSV-4821, "302" e
"Marina Duarte" não têm por onde entrar na sessão do 101, diga o morador o que disser.

### 3. Nada se perde no reinício

**Onde:** [src/aurora/runtime.py:32](src/aurora/runtime.py#L32),
[src/aurora/agentes.py:138-145](src/aurora/agentes.py#L138-L145) e
[src/aurora/repositorio.py](src/aurora/repositorio.py).

```python
# src/aurora/runtime.py
session_service = SqliteSessionService(str(DB_SESSOES))   # .data/sessoes.db
```

**Por que não depende do modelo:** sessões e eventos ficam no `SqliteSessionService`; reservas,
visitantes, a ligação sessão↔apartamento e as pendências ficam em `.data/condominio.db`. Nenhum estado
necessário vive só em memória: o Runner é recriado no startup e lê tudo do disco. Com o `App`
resumable, uma pendência criada **antes** de reiniciar a API pode ser aprovada **depois**, e executa uma
única vez (testado). Os códigos de reserva são gerados com sorteio e registrados em `codigos_emitidos`
(chave primária), tabela que a restauração não apaga. Assim, nenhum código se repete, nem de reserva
cancelada.

### 4. O regulamento é consultado, não carregado

**Onde:** [src/aurora/regulamento.py:13-34](src/aurora/regulamento.py#L13-L34),
[src/aurora/agentes.py:128-136](src/aurora/agentes.py#L128-L136) e
[src/aurora/tools.py](src/aurora/tools.py) (`listar_capitulos`, `ler_capitulo`).

```python
# src/aurora/agentes.py
recepcao = LlmAgent(
    name="recepcao",
    ...
    instruction=INSTRUCAO_RECEPCAO,  # sem regulamento (Garantia 4)
    sub_agents=[reservas, visitantes],
    tools=[AgentTool(regulamento)],
    ...
)
```

**Por que não depende do modelo:** são duas camadas de código. (1) O regulamento é dividido pelos 14
cabeçalhos `## Capítulo ...`, e a tool `ler_capitulo` devolve **um** capítulo; `listar_capitulos`
devolve só números e títulos. (2) O especialista roda como `AgentTool`, cuja sessão interna é
descartada: na sessão do morador entram apenas a pergunta e a resposta final. O agente principal não
recebe o regulamento nas instruções. No passo 12, a varredura dos eventos por qualquer sequência de 8
palavras de capítulos que não sejam o IV encontrou **0** ocorrências (e o mesmo verificador detecta um
trecho real quando ele é injetado de propósito).

### 5. Dois moradores, uma reserva

**Onde:** [src/aurora/repositorio.py:27](src/aurora/repositorio.py#L27) e
[src/aurora/repositorio.py:141-158](src/aurora/repositorio.py#L141-L158).

```sql
-- src/aurora/repositorio.py
CREATE UNIQUE INDEX IF NOT EXISTS ux_reserva_ativa ON reservas(area, data) WHERE status = 'ativa';
```

```python
# src/aurora/repositorio.py
        try:
            con.execute(
                "INSERT INTO reservas (codigo, apartamento, area, data, status, criada_em)"
                " VALUES (?, ?, ?, ?, 'ativa', ?)",
                (codigo, apartamento, area, data, _agora()),
            )
        except sqlite3.IntegrityError:
            return None
```

**Por que não depende do modelo:** a exclusividade é imposta pelo SQLite **no instante do INSERT**. Não
há "conferir e depois gravar": o próprio INSERT é a verificação, e o índice único parcial rejeita a
segunda reserva ativa para a mesma área e data, mesmo que ela chegue um milissegundo depois. A
conferência feita antes de pedir confirmação serve só para avisar cedo o morador. Quem perde a corrida
recebe `indisponivel`, que o agente transforma numa resposta normal (HTTP 200). Cancelamento muda o
status para `cancelada`, e o índice parcial libera a data.

---

## Como rodar

### Pré-requisitos

- **Python 3.12+**.
- **[uv](https://docs.astral.sh/uv/getting-started/installation/)** (`pip install uv`,
  `winget install astral-sh.uv` ou `brew install uv`).
- Uma **chave do Google AI Studio** (https://aistudio.google.com/apikey).

Não há serviço externo: o armazenamento é SQLite, em arquivos dentro de `.data/` (fora do Git).

### Variáveis do `.env`

```bash
cp .env.example .env
```

| Variável | Obrigatória | Descrição |
|---|---|---|
| `GOOGLE_API_KEY` | sim | Chave do Google AI Studio. |
| `GOOGLE_GENAI_USE_VERTEXAI` | não | Mantenha `FALSE` (usa a API do AI Studio). |
| `AURORA_MODELO` | não | Modelo Gemini de todos os agentes. Vazio = `gemini-3.5-flash-lite`. |
| `AURORA_MODELO_PRINCIPAL`, `AURORA_MODELO_RESERVAS`, `AURORA_MODELO_VISITANTES`, `AURORA_MODELO_REGULAMENTO` | não | Modelo de um agente específico. Vazio = `AURORA_MODELO`. |

### Comandos

```bash
uv sync                    # instala as dependências travadas no uv.lock
uv run aurora-restaurar    # restaura os dados iniciais
uv run aurora-api          # sobe a API em http://localhost:8000 (Ctrl+C para parar)
```

- **`uv run aurora-restaurar`** volta reservas e visitantes ao estado de `dados/` e **apaga as sessões
  e as pendências**, para que cada execução comece limpa. Rode com a API parada. Os códigos de reserva
  já emitidos continuam registrados, então um código nunca se repete.
- **`uv run aurora-api`** sobe a API. Subir de novo com o mesmo comando, sem restaurar, mantém sessões,
  eventos, reservas, visitantes e pendências.

Verificação rápida:

```bash
curl -s localhost:8000/apartamentos/101/reservas     # RSV-1377
curl -s localhost:8000/apartamentos/302/visitantes   # Marina Duarte
```

Contrato completo das rotas: [specs/001-assistente-aurora/contracts/api.md](specs/001-assistente-aurora/contracts/api.md).

### Sobre a cota do free tier

O fluxo completo do avaliador faz cerca de **46 chamadas** ao modelo. Com o `gemini-3.5-flash-lite`
no free tier (15 requisições por minuto, 500 por dia, nos limites do projeto usado no desenvolvimento),
cabe com folga no limite diário. Em rajadas, como no passo 14, o limite **por minuto** pode ser
atingido: a API faz retry automático com espera crescente para respostas 429 e 5xx
([src/aurora/config.py](src/aurora/config.py)), então a resposta só demora alguns segundos a mais. O
`gemini-3.6-flash` tinha só 20 requisições por dia nesse projeto, o que não cobre uma execução do
fluxo; por isso o padrão é o *lite*. Os limites mudam: confira os do seu projeto em
https://aistudio.google.com/rate-limit.

---

## Decisões e histórico de iterações

O trabalho seguiu SDD com spec-kit; os artefatos estão em [specs/001-assistente-aurora/](specs/001-assistente-aurora/)
(spec, plan, research com as evidências, data model, contrato e tasks).

| # | O que foi feito | Por quê | Resultado |
|---|---|---|---|
| 1 | Spikes com um LLM falso roteirizado no ADK 2.16.0: 4 topologias × sessão SQLite × reinício entre o pedido e a aprovação | O enunciado avisa que a confirmação pode "aceitar e não executar" conforme a topologia e o serviço de sessão | As 4 retomaram; `task` + resumable pausa sem chamada extra ao modelo. Achado: reenviar ao ADK uma resposta já consumida trava a sessão, então a guarda de 409 ficou na API |
| 2 | Primeiro teste com o Gemini (passo 5) | — | **Falhou**: o especialista recusou cancelar a reserva do próprio morador. O principal repassou "para o apartamento 101" e o especialista não sabia o apartamento da sessão. Correção: os especialistas recebem `{apartamento}` do state |
| 3 | Passo 3 com instrução de recusa | Pedidos sobre outro apartamento | Critérios OK, mas o modelo *lite* **copiou o texto da regra** na resposta. Troquei a regra por um exemplo de frase |
| 4 | Teste de restart revelou regressão | — | O assistente passou a **recusar pedidos normais** do 102. Em vez de ajustar o prompt às cegas, **removi a lógica de recusa dos agentes**: a garantia sempre esteve nas tools, que só enxergam o apartamento da sessão. Depois disso, pedidos normais e tentativas de injeção passaram |
| 5 | 10 disputas simultâneas com o modelo real + fluxo completo em clone limpo | Gate de entrega | 10/10 e 44/44 |

**Lição principal:** com um modelo mais fraco, cada regra no prompt mostrou um efeito colateral (recusa
indevida, texto da regra vazando), enquanto as regras no código ficaram estáveis em todos os testes. É
exatamente a tensão que o desafio descreve.

## Limitações

- O modelo padrão é o `gemini-3.5-flash-lite`, por causa da cota do free tier. Modelos mais fortes
  podem ser configurados por agente no `.env`.
- O tom das respostas varia entre execuções (o enunciado só confere os pontos do fluxo do avaliador).
- Nos testes automatizados, a API foi parada com `taskkill /F` (encerramento forçado, mais brusco que
  o Ctrl+C do roteiro do avaliador); sessões, eventos e pendências sobreviveram.
- `aurora-restaurar` apaga as sessões: rode com a API parada.
