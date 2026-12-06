"""Execução do assistente: Runner do ADK + sessão persistida em SQLite + pendências.

Garantia 3: tudo o que precisa sobreviver a um reinício está em disco — sessões e eventos
no SqliteSessionService (.data/sessoes.db), dados e pendências em .data/condominio.db.
Nada que importe vive só em memória.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict

from google.adk.events.event import Event
from google.adk.runners import Runner
from google.adk.sessions.session import Session
from google.adk.sessions.sqlite_session_service import SqliteSessionService
from google.genai import types

from . import repositorio
from .agentes import app
from .config import APP_NAME, DB_SESSOES

log = logging.getLogger("aurora")

CONFIRMACAO = "adk_request_confirmation"
AVISO_PENDENTE = (
    "Há uma ação aguardando a sua confirmação no aplicativo. Ela só será executada depois que você "
    "confirmar ou recusar por lá."
)

session_service = SqliteSessionService(str(DB_SESSOES))
runner = Runner(app=app, session_service=session_service)

# Serializa turnos da MESMA sessão; sessões diferentes rodam em paralelo.
_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


async def criar_sessao(apartamento: str) -> str:
    """O apartamento é gravado uma única vez: no state da sessão e na tabela `sessoes`."""
    sessao = await session_service.create_session(
        app_name=APP_NAME, user_id=apartamento, state={"apartamento": apartamento}
    )
    repositorio.registrar_sessao(sessao.id, apartamento)
    return sessao.id


async def obter_sessao(session_id: str) -> Session | None:
    apartamento = repositorio.apartamento_da_sessao(session_id)
    if apartamento is None:
        return None
    return await session_service.get_session(app_name=APP_NAME, user_id=apartamento, session_id=session_id)


def _registrar_pendencias(session_id: str, evento: Event) -> None:
    """Toda chamada adk_request_confirmation vira uma pendência na tabela `confirmacoes`."""
    for chamada in evento.get_function_calls():
        if chamada.name != CONFIRMACAO or not chamada.id:
            continue
        args = chamada.args or {}
        original = args.get("originalFunctionCall") or {}
        confirmacao = args.get("toolConfirmation") or {}
        detalhes = confirmacao.get("payload") or original.get("args") or {}
        repositorio.registrar_confirmacao(chamada.id, session_id, original.get("name", "acao"), detalhes)


def _texto(evento: Event) -> str:
    if evento.author == "user" or not evento.content or not evento.content.parts or evento.partial:
        return ""
    return "".join(p.text for p in evento.content.parts if p.text and not p.thought).strip()


async def _executar(session_id: str, mensagem: types.Content) -> dict:
    apartamento = repositorio.apartamento_da_sessao(session_id)
    resposta = ""
    async with _locks[session_id]:
        async for evento in runner.run_async(user_id=apartamento, session_id=session_id, new_message=mensagem):
            _registrar_pendencias(session_id, evento)
            if texto := _texto(evento):
                resposta = texto
    pendentes = repositorio.listar_confirmacoes_pendentes(session_id)
    if not resposta and pendentes:
        resposta = AVISO_PENDENTE
    return {"resposta": resposta, "confirmacoes_pendentes": pendentes}


async def enviar_mensagem(session_id: str, texto: str) -> dict:
    return await _executar(session_id, types.Content(role="user", parts=[types.Part(text=texto)]))


async def responder_confirmacao(session_id: str, confirmacao_id: str, confirmado: bool) -> dict | None:
    """Garantia 1. Devolve None (=> 409) se o id não for uma pendência aberta desta sessão.

    O claim atômico acontece ANTES de qualquer chamada ao ADK: uma resposta repetida, de
    outra sessão ou inventada nunca chega ao Runner, então a ação não executa de novo.
    """
    if not repositorio.responder_confirmacao(confirmacao_id, session_id, confirmado):
        return None
    resposta = types.FunctionResponse(id=confirmacao_id, name=CONFIRMACAO, response={"confirmed": confirmado})
    return await _executar(session_id, types.Content(role="user", parts=[types.Part(function_response=resposta)]))
