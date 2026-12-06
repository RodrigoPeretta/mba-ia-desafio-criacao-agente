"""Caminhos, variáveis de ambiente e configuração dos modelos."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from google.genai import types

RAIZ = Path(__file__).resolve().parents[2]
DADOS = RAIZ / "dados"
DATA = RAIZ / ".data"
DB_CONDOMINIO = DATA / "condominio.db"
DB_SESSOES = DATA / "sessoes.db"

APP_NAME = "aurora"
MODELO_PADRAO = "gemini-3.5-flash-lite"

load_dotenv(RAIZ / ".env")
DATA.mkdir(exist_ok=True)


def modelo(agente: str) -> str:
    """Modelo do agente: AURORA_MODELO_<AGENTE>, senão AURORA_MODELO, senão o padrão."""
    especifico = os.getenv(f"AURORA_MODELO_{agente.upper()}", "").strip()
    geral = os.getenv("AURORA_MODELO", "").strip()
    return especifico or geral or MODELO_PADRAO


def config_geracao() -> types.GenerateContentConfig:
    """Retry com backoff exponencial para limite de taxa (429) e indisponibilidade (5xx)."""
    return types.GenerateContentConfig(
        temperature=0.2,
        http_options=types.HttpOptions(
            retry_options=types.HttpRetryOptions(
                attempts=6,
                initial_delay=2.0,
                max_delay=30.0,
                exp_base=2.0,
                http_status_codes=[429, 500, 502, 503, 504],
            )
        ),
    )
