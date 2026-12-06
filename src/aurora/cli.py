"""Comandos do projeto: `uv run aurora-restaurar` e `uv run aurora-api`."""

from __future__ import annotations


def restaurar() -> None:
    from . import repositorio

    resumo = repositorio.restaurar()
    print(
        f"Dados restaurados a partir de dados/: {resumo['reservas']} reservas, "
        f"{resumo['visitantes']} visitantes. Sessões e confirmações apagadas."
    )


def api() -> None:
    import uvicorn

    uvicorn.run("aurora.api:app", host="127.0.0.1", port=8000, workers=1, reload=False)
