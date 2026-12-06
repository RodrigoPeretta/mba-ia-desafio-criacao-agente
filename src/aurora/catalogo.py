"""Dados somente leitura do condomínio (apartamentos e áreas) e validações de entrada."""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date
from functools import lru_cache

from .config import DADOS


@lru_cache
def apartamentos() -> dict[str, str]:
    """numero -> morador. O nome do morador nunca é devolvido pelas tools."""
    lista = json.loads((DADOS / "apartamentos.json").read_text(encoding="utf-8"))
    return {a["numero"]: a["morador"] for a in lista}


@lru_cache
def areas() -> dict[str, dict]:
    """id -> {"id", "nome", "taxa"}."""
    lista = json.loads((DADOS / "areas.json").read_text(encoding="utf-8"))
    return {a["id"]: a for a in lista}


def apartamento_existe(numero: str) -> bool:
    return numero in apartamentos()


def _palavras(texto: str) -> set[str]:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return {p for p in "".join(c if c.isalnum() else " " for c in sem_acento.lower()).split() if len(p) > 2}


_PALAVRAS_CHAVE = {
    "salao-de-festas": {"salao", "festa", "festas"},
    "churrasqueira": {"churrasqueira", "churrasco"},
    "quadra": {"quadra", "poliesportiva"},
}


def resolver_area(texto: str) -> dict | None:
    """Casa id, nome ou palavra-chave com uma área. None se não houver correspondência única."""
    if not texto:
        return None
    if texto in areas():
        return areas()[texto]
    palavras = _palavras(texto)
    candidatas = [
        a
        for a in areas().values()
        if palavras & (_PALAVRAS_CHAVE.get(a["id"], set()) | _palavras(a["nome"]) | _palavras(a["id"]))
    ]
    return candidatas[0] if len(candidatas) == 1 else None


def nomes_das_areas() -> str:
    return ", ".join(f'{a["nome"]} ({a["id"]})' for a in areas().values())


def validar_data(texto: str) -> str | None:
    """Devolve a data normalizada AAAA-MM-DD ou None se inválida."""
    texto = (texto or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto):
        return None
    try:
        return date.fromisoformat(texto).isoformat()
    except ValueError:
        return None
