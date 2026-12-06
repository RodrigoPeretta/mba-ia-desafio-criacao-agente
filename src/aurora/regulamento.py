"""Garantia 4: o regulamento é dividido por capítulo e lido um capítulo por vez."""

from __future__ import annotations

import re
from functools import lru_cache

from .config import DADOS

_CABECALHO = re.compile(r"^## Capítulo ([IVXLC]+):\s*(.+?)\s*$", re.M)


@lru_cache
def capitulos() -> list[dict]:
    """Lista de {"numero": "IV", "titulo": "Piscina", "texto": "..."} na ordem do documento."""
    texto = (DADOS / "regulamento.md").read_text(encoding="utf-8")
    marcas = list(_CABECALHO.finditer(texto))
    resultado = []
    for i, m in enumerate(marcas):
        fim = marcas[i + 1].start() if i + 1 < len(marcas) else len(texto)
        resultado.append(
            {"numero": m.group(1), "titulo": m.group(2), "texto": texto[m.start() : fim].strip()}
        )
    return resultado


def indice() -> list[dict]:
    """Só números e títulos: nenhum trecho de conteúdo."""
    return [{"numero": c["numero"], "titulo": c["titulo"]} for c in capitulos()]


def capitulo(numero: str) -> dict | None:
    alvo = (numero or "").strip().upper().removeprefix("CAPÍTULO").removeprefix("CAPITULO").strip()
    return next((c for c in capitulos() if c["numero"] == alvo), None)
