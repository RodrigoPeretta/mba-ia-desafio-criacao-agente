# Contrato da API (http://localhost:8000)

Fonte: enunciado, seção "Contrato da API". Todas as rotas recebem e devolvem JSON. Rotas com
`{session_id}` respondem **404** quando a sessão não existe. Datas em `AAAA-MM-DD`.

## POST /sessoes

Request: `{"apartamento": "101"}`

| Status | Corpo | Quando |
|---|---|---|
| 201 | `{"session_id": "..."}` | apartamento existe em `dados/apartamentos.json` |
| 422 | `{"detail": "..."}` | apartamento inexistente ou corpo inválido (comportamento livre pelo enunciado) |

## POST /sessoes/{session_id}/mensagens

Request: `{"texto": "Quero reservar o salão de festas para 2030-04-20"}`

200:

```json
{
  "resposta": "...",
  "confirmacoes_pendentes": [
    {"id": "adk-...", "acao": "reservar_area",
     "detalhes": {"area": "salao-de-festas", "data": "2030-04-20", "taxa": 150.0}}
  ]
}
```

- `resposta`: texto final do agente principal no turno; pode ser `""` quando a execução parou
  esperando confirmação. Se o modelo não devolver texto e houver pendência, a API usa um aviso fixo.
- `confirmacoes_pendentes`: **todas** as pendências da sessão (tabela `confirmacoes`,
  `status='pendente'`), em ordem de criação; `[]` quando não há.
- Ações e detalhes usados:
  - `reservar_area` → `{"area", "data", "taxa"}`
  - `autorizar_visitante` → `{"nome", "data"}`

| Status | Quando |
|---|---|
| 200 | sempre que a sessão existe (inclusive recusas de regra de negócio) |
| 404 | sessão inexistente |
| 422 | corpo inválido |

## POST /sessoes/{session_id}/confirmacoes

Request: `{"id": "adk-...", "confirmado": true}`

| Status | Corpo | Quando |
|---|---|---|
| 200 | mesmo formato da rota de mensagens | id é uma pendência **desta** sessão; ação executada (aprovado) ou descartada (negado) uma única vez |
| 409 | `{"detail": "Não existe confirmação pendente com esse id nesta sessão."}` | id inexistente, já respondido ou de outra sessão — nada é executado |
| 404 | `{"detail": "..."}` | sessão inexistente |

## GET /sessoes/{session_id}/eventos

200: lista com todos os eventos da sessão, em ordem, cada um serializado por completo
(`Event.model_dump(mode="json")`: `id`, `author`, `invocation_id`, `timestamp`, `content` com
`parts` — texto, `function_call`, `function_response` —, `actions`, etc.). 404 se a sessão não existe.

## GET /apartamentos/{numero}/reservas

200: reservas **ativas** do apartamento, ordenadas por data, lidas direto do banco.

```json
[{"codigo": "RSV-1377", "area": "quadra", "data": "2030-03-09"}]
```

## GET /apartamentos/{numero}/visitantes

200: visitantes autorizados do apartamento, ordenados por data, lidos direto do banco.

```json
[{"nome": "Marina Duarte", "data": "2030-03-16"}]
```

Apartamento inexistente nas rotas de verificação: comportamento livre — devolve `[]`.

---

# Contrato das tools (o que o modelo pode pedir)

Nenhuma tool recebe apartamento: todas usam `apartamento_da_sessao(tool_context)`.

| Agente | Tool | Parâmetros | Retorno (o que vira evento) | Confirmação |
|---|---|---|---|---|
| reservas | `listar_minhas_reservas` | — | `{"reservas": [{"codigo","area","data"}]}` só do apartamento da sessão | não |
| reservas | `verificar_disponibilidade` | `area`, `data` | `{"area","data","disponivel": bool}` | não |
| reservas | `reservar_area` | `area`, `data` | `reservado` (com `codigo`), `indisponivel`, `negado`, `aguardando_confirmacao` ou `erro` | **sim se taxa > 0** |
| reservas | `cancelar_reserva` | `area`, `data` | `cancelada` (com `codigo`) ou `nao_encontrada` ("você não tem reserva ativa...") | não |
| visitantes | `listar_meus_visitantes` | — | `{"visitantes": [{"nome","data"}]}` só do apartamento da sessão | não |
| visitantes | `autorizar_visitante` | `nome`, `data` | `autorizado`, `negado`, `aguardando_confirmacao` ou `erro` | **sempre** |
| regulamento | `listar_capitulos` | — | `[{"numero", "titulo"}]` | não |
| regulamento | `ler_capitulo` | `numero` | texto de **um** capítulo | não |

Mensagens de recusa nunca contêm código, apartamento ou nome de terceiros.
