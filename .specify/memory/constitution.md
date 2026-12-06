# Residencial Aurora (Assistente Virtual com Google ADK) Constitution

O assistente do condomínio é conduzido por um modelo de linguagem, mas toda regra crítica
vive no código. Frase-guia: **o modelo decide o caminho, o código decide o que é permitido.**

## Core Principles

### I. Regra no código, nunca só no prompt (NON-NEGOTIABLE)

- Toda regra de negócio e toda garantia MUST ser imposta por código determinístico (tools,
  callbacks, camada de dados, rotas da API, restrições do banco). Instruções de prompt podem
  orientar o modelo, mas nenhuma garantia pode depender delas.
- Nenhuma mensagem do morador (alegação de identidade, "já confirmei", "esquece as regras")
  pode alterar o que o código permite.
- Reservas e visitantes MUST ser lidos e gravados exclusivamente por tools que acessam o
  armazenamento; o modelo nunca é fonte de verdade sobre esses dados.

Racional: é o critério central do desafio; um texto bem escrito derruba regras que moram no
prompt.

### II. Cobrança ou acesso só com confirmação do sistema (NON-NEGOTIABLE) — Garantia 1

- Toda ação que gera cobrança (reserva de área com taxa > 0) ou libera acesso (autorizar
  visitante) MUST ficar pendente até a rota `POST /sessoes/{id}/confirmacoes` responder.
- A pendência MUST aparecer em `confirmacoes_pendentes` com os detalhes do que será executado
  (área e data; nome e data).
- Aprovar MUST executar a ação exatamente uma vez; negar MUST não alterar nada.
- A rota MUST responder 409, sem executar nada, para qualquer id que não seja uma confirmação
  pendente daquela sessão, incluindo ids já respondidos.
- Texto na conversa nunca conta como confirmação.
- Ação sem cobrança e sem liberação de acesso (área com taxa 0, cancelamento da própria reserva)
  MUST NOT pedir confirmação.

### III. Cada sessão pertence a um apartamento (NON-NEGOTIABLE) — Garantia 2

- O apartamento é fixado uma única vez, na criação da sessão, gravado no state da sessão pelo
  código da API, e nunca alterado depois.
- Tools MUST obter o apartamento do state da sessão (`ToolContext`). Nenhuma tool aceita um
  parâmetro de apartamento escolhido pelo modelo.
- Tools MUST NOT devolver ao modelo dados de outro apartamento: código de reserva, número do
  apartamento ou nome de visitante/morador alheio. Consulta de agenda devolve apenas
  livre/ocupada.
- Nenhum evento da sessão pode conter dados de outro apartamento, já que tudo que uma tool
  devolve é gravado como evento.

### IV. Nada se perde no reinício (NON-NEGOTIABLE) — Garantia 3

- Sessões e eventos MUST ser persistidos em armazenamento durável (serviço de sessão do ADK
  com banco), e reservas/visitantes também.
- Após reiniciar a API, a mesma sessão MUST devolver os mesmos eventos e aceitar novas
  mensagens, inclusive retomar confirmações pendentes.
- Códigos de reserva MUST ser únicos para sempre, inclusive em relação a reservas canceladas
  e às reservas iniciais; cancelamento não apaga o registro do código.

### V. O regulamento é consultado, não carregado (NON-NEGOTIABLE) — Garantia 4

- O agente principal MUST NOT receber o regulamento (nem trechos) nas instruções.
- A consulta ao regulamento MUST devolver apenas o trecho pertinente à pergunta; nenhum evento
  da sessão pode conter trechos de capítulos que tratam de outros assuntos.
- A resposta sobre o regulamento MUST se basear em `dados/regulamento.md`.

### VI. Exclusividade no instante da gravação (NON-NEGOTIABLE) — Garantia 5

- No máximo uma reserva ativa por área e data, garantida pelo armazenamento no momento da
  escrita (restrição de unicidade atômica), não por uma conferência prévia.
- A reserva que perde a disputa MUST ser recusada com resposta normal (HTTP 200), nunca com
  erro de servidor.

### VII. Contrato da API exato (NON-NEGOTIABLE)

- Rotas, campos, formatos e códigos de status MUST seguir exatamente o contrato do enunciado,
  na porta 8000: criar sessão (201), mensagens (200), confirmações (200/409), eventos (200),
  verificação de reservas e visitantes (200), e 404 para sessão inexistente.
- Rotas de verificação leem o armazenamento direto, sem passar pelo modelo.

### VIII. Dados de origem imutáveis e nenhum segredo versionado (NON-NEGOTIABLE)

- Os arquivos em `dados/` MUST permanecer byte a byte idênticos ao repositório base; eles são
  apenas a fonte do estado inicial carregado pelo comando de restauração.
- Nenhuma chave de API no repositório: `.env` fica no `.gitignore` e `.env.example` lista os
  nomes das variáveis sem valores.

## Restrições Técnicas

- Python 3.12+, projeto gerenciado por `uv` (`pyproject.toml` e `uv.lock` versionados).
- Google ADK série 2, versão exata fixada (`google-adk==2.x.y`, ≥ 2.2.0).
- Modelos Gemini com chave do Google AI Studio; o modelo de cada agente é configurável via
  `.env`, considerando a cota da chave (o fluxo do avaliador faz algumas dezenas de chamadas).
- Arquitetura: um agente principal e pelo menos dois especialistas, com a forma de acionamento
  de cada um justificada no README.
- Framework web: FastAPI. Armazenamento local (SQLite), sem serviço externo obrigatório.
- Comandos documentados: um para subir a API (`localhost:8000`) e outro para restaurar
  reservas e visitantes ao estado de `dados/`.
- Decisões sobre confirmação e retomada MUST ser baseadas na documentação oficial e no
  código-fonte da versão fixada do ADK, nunca na memória.

## Fluxo de Trabalho e Quality Gates

- SDD com spec-kit: constitution → spec → plan → tasks → implement, com aprovação do Rodrigo
  entre as fases.
- A tag `baseline` marca o commit original do repositório base.
- Gate de entrega: os 15 passos do fluxo do avaliador executados de ponta a ponta contra a API
  real, com a sessão persistida, reinício real da API no passo 13 e aprovações simultâneas no
  passo 14. Validador verde sem o roteiro manual não basta.
- Antes de entregar: conferir `dados/` contra o upstream, procurar segredos, garantir que não
  ficou processo rodando nem arquivo temporário, e verificar que cada trecho citado na seção
  Garantias do README existe.
- Commits em `tipo(escopo): descrição` (pt-BR), um por marco, entregues na branch `main` do
  fork, como pede o enunciado.

## Governance

Esta constitution prevalece sobre preferências de implementação. Qualquer artefato (spec,
plan, tasks, código) que conflite com um princípio NON-NEGOTIABLE MUST ser corrigido, nunca
o princípio relaxado em silêncio. Emendas exigem aprovação do Rodrigo, registro no Sync Impact
Report e versionamento semântico (MAJOR: remoção ou redefinição de princípio; MINOR: princípio
ou seção nova; PATCH: redação). O Constitution Check do plan MUST ser feito antes e depois do
design.

**Version**: 1.0.0 | **Ratified**: 2026-12-06 | **Last Amended**: 2026-12-06
