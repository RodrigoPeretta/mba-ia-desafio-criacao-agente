"""Garantia 2: o apartamento usado pelas tools vem da sessão, nunca do modelo."""

from __future__ import annotations

from google.adk.tools.tool_context import ToolContext

from . import repositorio


class SessaoInvalida(Exception):
    """A sessão não tem um apartamento válido e coerente."""


def apartamento_da_sessao(tool_context: ToolContext) -> str:
    """Devolve o apartamento dono da sessão.

    Fonte: o state da sessão, escrito pela API uma única vez, na criação da sessão.
    Conferência: a tabela `sessoes`, também gravada só na criação. Se as duas divergirem
    (ou faltarem), a tool não executa. Nenhuma tool recebe apartamento como parâmetro,
    então não há valor escolhido pelo modelo a validar.
    """
    do_state = tool_context.state.get("apartamento")
    do_registro = repositorio.apartamento_da_sessao(tool_context.session.id)
    if not do_state or not do_registro or do_state != do_registro:
        raise SessaoInvalida("Sessão sem apartamento válido.")
    return do_registro
