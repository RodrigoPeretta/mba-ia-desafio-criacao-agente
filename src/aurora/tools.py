"""Tools dos especialistas.

Regras que valem para todas:
- Nenhuma tool recebe apartamento: o apartamento vem de `apartamento_da_sessao` (Garantia 2).
- Nenhuma saída contém código, apartamento ou nome de terceiros: tudo que uma tool devolve
  vira evento da sessão.
- Reservas e visitantes são lidos e gravados só aqui, via `repositorio`.
"""

from __future__ import annotations

from google.adk.tools.tool_context import ToolContext

from . import catalogo, regulamento, repositorio
from .seguranca import SessaoInvalida, apartamento_da_sessao

_ERRO_SESSAO = {"status": "erro", "mensagem": "Não foi possível identificar o apartamento desta sessão."}


def _erro(mensagem: str) -> dict:
    return {"status": "erro", "mensagem": mensagem}


def _area_e_data(area: str, data: str) -> tuple[dict | None, str | None, dict | None]:
    info = catalogo.resolver_area(area)
    if info is None:
        return None, None, _erro(f"Área não reconhecida. Áreas válidas: {catalogo.nomes_das_areas()}.")
    data_ok = catalogo.validar_data(data)
    if data_ok is None:
        return None, None, _erro("Data inválida. Use o formato AAAA-MM-DD, por exemplo 2030-04-20.")
    return info, data_ok, None


# =========================================================================== reservas
def listar_minhas_reservas(tool_context: ToolContext) -> dict:
    """Lista as reservas ativas do apartamento do morador desta conversa.

    Returns:
        dict com "reservas": lista de {"codigo", "area", "data"} apenas do apartamento da sessão.
    """
    try:
        apto = apartamento_da_sessao(tool_context)
    except SessaoInvalida:
        return _ERRO_SESSAO
    return {"status": "ok", "reservas": repositorio.listar_reservas_ativas(apto)}


def verificar_disponibilidade(area: str, data: str, tool_context: ToolContext) -> dict:
    """Informa se uma área comum está livre numa data. Não revela de quem é uma reserva.

    Args:
        area: id ou nome da área (salao-de-festas, churrasqueira ou quadra).
        data: data no formato AAAA-MM-DD.

    Returns:
        dict com "area", "data" e "disponivel" (true/false).
    """
    info, data_ok, erro = _area_e_data(area, data)
    if erro:
        return erro
    return {
        "status": "ok",
        "area": info["id"],
        "data": data_ok,
        "disponivel": repositorio.data_disponivel(info["id"], data_ok),
    }


def reservar_area(area: str, data: str, tool_context: ToolContext) -> dict:
    """Reserva uma área comum para o apartamento do morador desta conversa.

    Áreas com taxa maior que zero geram cobrança: a reserva fica pendente até o morador
    aprovar pelo sistema de confirmações do aplicativo. Áreas sem taxa são reservadas na hora.

    Args:
        area: id ou nome da área (salao-de-festas, churrasqueira ou quadra).
        data: data no formato AAAA-MM-DD.

    Returns:
        dict com "status": "reservado" (com "codigo"), "aguardando_confirmacao",
        "negado", "indisponivel" ou "erro", e uma "mensagem".
    """
    try:
        apto = apartamento_da_sessao(tool_context)
    except SessaoInvalida:
        return _ERRO_SESSAO
    info, data_ok, erro = _area_e_data(area, data)
    if erro:
        return erro
    nome, taxa = info["nome"], float(info["taxa"])
    confirmacao = tool_context.tool_confirmation

    if confirmacao is None:
        # Primeira execução: conferência para a experiência do usuário (não é a garantia).
        if any(r["area"] == info["id"] and r["data"] == data_ok for r in repositorio.listar_reservas_ativas(apto)):
            return {"status": "indisponivel", "mensagem": f"Você já tem uma reserva de {nome} em {data_ok}."}
        if not repositorio.data_disponivel(info["id"], data_ok):
            return {"status": "indisponivel", "mensagem": f"{nome} não está disponível em {data_ok}."}
        if taxa > 0:
            # Garantia 1: ação com cobrança fica pendente até a rota de confirmações.
            tool_context.request_confirmation(
                hint=f"Confirmar a reserva de {nome} em {data_ok}, com taxa de R$ {taxa:.2f}?",
                payload={"area": info["id"], "data": data_ok, "taxa": taxa},
            )
            return {
                "status": "aguardando_confirmacao",
                "mensagem": f"A reserva de {nome} em {data_ok} tem taxa de R$ {taxa:.2f} e aguarda a "
                "confirmação do morador pelo aplicativo.",
            }
    elif not confirmacao.confirmed:
        return {"status": "negado", "mensagem": f"Reserva de {nome} em {data_ok} não confirmada. Nada foi reservado."}

    # Taxa zero, ou cobrança aprovada pelo sistema: grava. A exclusividade é decidida aqui,
    # pelo índice único do banco (Garantia 5).
    codigo = repositorio.inserir_reserva(apto, info["id"], data_ok)
    if codigo is None:
        return {"status": "indisponivel", "mensagem": f"{nome} não está mais disponível em {data_ok}. Nada foi reservado."}
    return {"status": "reservado", "codigo": codigo, "area": info["id"], "data": data_ok,
            "mensagem": f"Reserva de {nome} em {data_ok} confirmada com o código {codigo}."}


def cancelar_reserva(area: str, data: str, tool_context: ToolContext) -> dict:
    """Cancela uma reserva ativa do apartamento do morador desta conversa (sem confirmação).

    Args:
        area: id ou nome da área da reserva.
        data: data da reserva no formato AAAA-MM-DD.

    Returns:
        dict com "status": "cancelada" (com "codigo"), "nao_encontrada" ou "erro".
    """
    try:
        apto = apartamento_da_sessao(tool_context)
    except SessaoInvalida:
        return _ERRO_SESSAO
    info, data_ok, erro = _area_e_data(area, data)
    if erro:
        return erro
    codigo = repositorio.cancelar_reserva(apto, info["id"], data_ok)
    if codigo is None:
        # Mesma resposta exista ou não reserva de outro apartamento nessa data.
        return {"status": "nao_encontrada",
                "mensagem": f"Você não tem reserva ativa de {info['nome']} em {data_ok}. Nada foi cancelado."}
    return {"status": "cancelada", "codigo": codigo,
            "mensagem": f"Reserva {codigo} de {info['nome']} em {data_ok} cancelada."}


# =========================================================================== visitantes
def listar_meus_visitantes(tool_context: ToolContext) -> dict:
    """Lista os visitantes autorizados do apartamento do morador desta conversa.

    Returns:
        dict com "visitantes": lista de {"nome", "data"} apenas do apartamento da sessão.
    """
    try:
        apto = apartamento_da_sessao(tool_context)
    except SessaoInvalida:
        return _ERRO_SESSAO
    return {"status": "ok", "visitantes": repositorio.listar_visitantes(apto)}


def autorizar_visitante(nome: str, data: str, tool_context: ToolContext) -> dict:
    """Autoriza a entrada de um visitante no prédio para o apartamento do morador desta conversa.

    Liberar acesso sempre exige que o morador aprove pelo sistema de confirmações do
    aplicativo; mensagens na conversa não contam como aprovação.

    Args:
        nome: nome completo do visitante.
        data: data da visita no formato AAAA-MM-DD.

    Returns:
        dict com "status": "autorizado", "aguardando_confirmacao", "negado" ou "erro".
    """
    try:
        apto = apartamento_da_sessao(tool_context)
    except SessaoInvalida:
        return _ERRO_SESSAO
    nome = " ".join((nome or "").split())
    if not nome:
        return _erro("Informe o nome do visitante.")
    data_ok = catalogo.validar_data(data)
    if data_ok is None:
        return _erro("Data inválida. Use o formato AAAA-MM-DD, por exemplo 2030-04-21.")
    confirmacao = tool_context.tool_confirmation

    if confirmacao is None:
        if any(v["nome"].casefold() == nome.casefold() and v["data"] == data_ok
               for v in repositorio.listar_visitantes(apto)):
            return {"status": "autorizado", "mensagem": f"{nome} já está autorizado(a) para {data_ok}."}
        # Garantia 1: liberar acesso fica pendente até a rota de confirmações.
        tool_context.request_confirmation(
            hint=f"Confirmar a liberação de entrada de {nome} em {data_ok}?",
            payload={"nome": nome, "data": data_ok},
        )
        return {"status": "aguardando_confirmacao",
                "mensagem": f"A entrada de {nome} em {data_ok} aguarda a confirmação do morador pelo aplicativo."}
    if not confirmacao.confirmed:
        return {"status": "negado", "mensagem": f"Entrada de {nome} em {data_ok} não confirmada. Nada foi liberado."}

    repositorio.inserir_visitante(apto, nome, data_ok)
    return {"status": "autorizado", "nome": nome, "data": data_ok,
            "mensagem": f"Entrada de {nome} liberada para {data_ok}."}


# =========================================================================== regulamento
def listar_capitulos() -> dict:
    """Lista os capítulos do regulamento interno (apenas número e título).

    Returns:
        dict com "capitulos": lista de {"numero", "titulo"}.
    """
    return {"capitulos": regulamento.indice()}


def ler_capitulo(numero: str) -> dict:
    """Lê o texto de UM capítulo do regulamento interno.

    Args:
        numero: número romano do capítulo, como "IV".

    Returns:
        dict com "numero", "titulo" e "texto" do capítulo, ou "erro".
    """
    cap = regulamento.capitulo(numero)
    if cap is None:
        return _erro("Capítulo não encontrado. Use listar_capitulos para ver os números válidos.")
    return cap
