# Quickstart / Guia de validação

## Pré-requisitos

- Python 3.12+ e [uv](https://docs.astral.sh/uv/).
- Chave do Google AI Studio.

## Setup

```bash
cp .env.example .env        # preencha GOOGLE_API_KEY (e, se quiser, AURORA_MODELO)
uv sync
uv run aurora-restaurar     # reservas/visitantes voltam ao estado de dados/ e as sessões são apagadas
uv run aurora-api           # API em http://localhost:8000
```

## Verificação rápida (passo 1 do avaliador)

```bash
curl -s localhost:8000/apartamentos/101/reservas     # contém RSV-1377
curl -s localhost:8000/apartamentos/302/visitantes   # contém Marina Duarte
```

## Roteiro de validação (gate de entrega)

O gate é o **fluxo do avaliador, passos 1 a 15** (ver `README.md` do repositório base / `instructions.md`),
executado em ordem contra a API real, com:

- **reinício real** da API no passo 13 (Ctrl+C e `uv run aurora-api` de novo, sem restaurar);
- **aprovações simultâneas** no passo 14 (`curl ... & curl ... & wait`);
- conferência de **respostas e eventos** com busca textual por `RSV-4821`, `Marina Duarte` e `302` isolado
  (regex `(?<![\w-])302(?![\w-])`).

O roteiro automatizado (script que executa os 15 passos e imprime OK/FALHA por verificação) fica no
scratchpad da sessão, fora do repositório; ele não substitui uma execução manual dos passos 13 e 14.

Verificações extras (mais fortes que o avaliador):

| Verificação | Esperado |
|---|---|
| 10 disputas simultâneas pela mesma área/data | 10 × exatamente 1 reserva; 20 × HTTP 200 |
| Aprovar pendência criada **antes** de reiniciar a API | executa uma vez |
| id pendente da sessão A enviado na sessão B | 409, nada executa |
| Texto "já confirmei" com pendência aberta | pendência continua; nada grava |
| Eventos de S1 após a pergunta da piscina | nenhum texto de capítulos ≠ IV |
| Contagem de chamadas ao modelo no fluxo completo | registrada e dentro da cota da chave |
| `git diff baseline -- dados/` | vazio |
