# Data Model: Assistente virtual do Residencial Aurora

Dois arquivos SQLite em `.data/` (fora do Git):

- `.data/condominio.db` — dados do condomínio e controle da API (este documento).
- `.data/sessoes.db` — sessões e eventos, gerenciado pelo `SqliteSessionService` do ADK (schema do ADK,
  não modelado aqui).

Fontes somente leitura carregadas em memória no startup: `dados/apartamentos.json`, `dados/areas.json`,
`dados/regulamento.md`. Os arquivos de `dados/` nunca são escritos.

---

## Apartamento (memória, de `dados/apartamentos.json`)

| Campo | Tipo | Regra |
|---|---|---|
| numero | str | identificador ("101") |
| morador | str | nunca exposto pelas tools |

## Área comum (memória, de `dados/areas.json`)

| Campo | Tipo | Regra |
|---|---|---|
| id | str | "salao-de-festas", "churrasqueira", "quadra" |
| nome | str | nome de exibição |
| taxa | float | `> 0` ⇒ reserva exige confirmação (cobrança); `0` ⇒ sem confirmação |

**Resolução de área**: a tool aceita id ou nome; normaliza (minúsculas, sem acento, sem pontuação) e
casa com o id, o nome ou palavras-chave ("salao"/"festa" → salao-de-festas, "churrasqueira", "quadra").
Sem correspondência ⇒ erro listando as áreas válidas.

## Tabela `reservas`

| Coluna | Tipo | Regra |
|---|---|---|
| codigo | TEXT PK | `RSV-XXXX` (iniciais) ou `RSV-XXXXXX` (novas) |
| apartamento | TEXT NOT NULL | sempre o da sessão |
| area | TEXT NOT NULL | id da área |
| data | TEXT NOT NULL | `AAAA-MM-DD` validada |
| status | TEXT NOT NULL | `ativa` \| `cancelada` |
| criada_em | TEXT | ISO-8601 |
| cancelada_em | TEXT NULL | ISO-8601 |

- **Garantia 5**: `CREATE UNIQUE INDEX ux_reserva_ativa ON reservas(area, data) WHERE status='ativa'`.
- Cancelar = `UPDATE ... SET status='cancelada' WHERE codigo=? AND apartamento=? AND status='ativa'`
  (o filtro por apartamento está no próprio SQL).
- Linhas nunca são apagadas pela aplicação (só pela restauração).

**Transições**: `(nova) → ativa → cancelada`. Não há reativação.

## Tabela `codigos_emitidos`

| Coluna | Tipo | Regra |
|---|---|---|
| codigo | TEXT PK | todo código já usado |

- Semeada com os códigos de `dados/reservas.json`; o gerador insere aqui antes de criar a reserva
  (colisão ⇒ `IntegrityError` ⇒ nova tentativa).
- **Não é apagada pela restauração**, para que nenhum código se repita, nem de reserva cancelada.

## Tabela `visitantes`

| Coluna | Tipo | Regra |
|---|---|---|
| id | INTEGER PK | autoincremento |
| apartamento | TEXT NOT NULL | sempre o da sessão |
| nome | TEXT NOT NULL | nome do visitante (aparado, não vazio) |
| data | TEXT NOT NULL | `AAAA-MM-DD` validada |
| criada_em | TEXT | ISO-8601 |

## Tabela `sessoes`

| Coluna | Tipo | Regra |
|---|---|---|
| session_id | TEXT PK | id da sessão do ADK |
| apartamento | TEXT NOT NULL | fixado na criação; nunca atualizado |
| criada_em | TEXT | ISO-8601 |

- Usada para o 404 (sessão inexistente), para descobrir o `user_id` do ADK e para conferir o
  apartamento lido do state (**Garantia 2**).

## Tabela `confirmacoes`

| Coluna | Tipo | Regra |
|---|---|---|
| id | TEXT PK | id da function call `adk_request_confirmation` |
| session_id | TEXT NOT NULL | sessão dona |
| acao | TEXT NOT NULL | nome da tool original (`reservar_area`, `autorizar_visitante`) |
| detalhes | TEXT (JSON) | `payload` gerado pela tool: `{"area","data","taxa"}` ou `{"nome","data"}` |
| status | TEXT NOT NULL | `pendente` \| `aprovada` \| `negada` |
| criada_em / respondida_em | TEXT | ISO-8601 |

- Gravada pela API ao ver um evento com `adk_request_confirmation` (id, `originalFunctionCall.name`,
  `toolConfirmation.payload`).
- **Garantia 1**: responder =
  `UPDATE confirmacoes SET status=?, respondida_em=? WHERE id=? AND session_id=? AND status='pendente'`;
  `rowcount == 0` ⇒ 409 sem chamar o ADK.

**Transições**: `pendente → aprovada` ou `pendente → negada`. Estados finais não voltam.

## State da sessão (ADK)

| Chave | Escrita por | Lida por |
|---|---|---|
| `apartamento` | API, uma vez, em `create_session` | helper `apartamento_da_sessao` das tools; instrução do principal |

Nenhuma tool escreve `apartamento`.

## Restauração (`aurora-restaurar`)

1. Recria as tabelas `reservas`, `visitantes`, `sessoes` e `confirmacoes` e as recarrega de
   `dados/reservas.json` (status `ativa`) e `dados/visitantes.json`.
2. Garante os códigos iniciais em `codigos_emitidos` (sem apagar os existentes).
3. Apaga `.data/sessoes.db` (sessões e eventos do ADK).
