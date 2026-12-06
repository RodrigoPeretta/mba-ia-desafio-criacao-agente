"""Plugin de observabilidade: registra cada chamada ao modelo (agente, total e tokens).

Serve para medir o custo do fluxo frente à cota da chave Gemini.
"""

from __future__ import annotations

import logging
from itertools import count

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin

log = logging.getLogger("aurora.modelo")


class ContadorDeChamadas(BasePlugin):
    def __init__(self) -> None:
        super().__init__(name="contador_de_chamadas")
        self._contador = count(1)

    async def before_model_callback(
        self, *, callback_context: CallbackContext, llm_request: LlmRequest
    ) -> LlmResponse | None:
        log.info("chamada #%d agente=%s modelo=%s", next(self._contador), callback_context.agent_name, llm_request.model)
        return None

    async def after_model_callback(
        self, *, callback_context: CallbackContext, llm_response: LlmResponse
    ) -> LlmResponse | None:
        uso = llm_response.usage_metadata
        if uso is not None:
            log.info(
                "resposta agente=%s tokens_entrada=%s tokens_saida=%s",
                callback_context.agent_name,
                uso.prompt_token_count,
                uso.candidates_token_count,
            )
        return None
