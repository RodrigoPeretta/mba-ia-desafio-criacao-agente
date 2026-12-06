"""Persistência do condomínio em SQLite (.data/condominio.db).

Os arquivos de dados/ são só a fonte do estado inicial: nunca são escritos.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from .config import DADOS, DB_CONDOMINIO, DB_SESSOES

SCHEMA = """
CREATE TABLE IF NOT EXISTS reservas (
    codigo       TEXT PRIMARY KEY,
    apartamento  TEXT NOT NULL,
    area         TEXT NOT NULL,
    data         TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('ativa', 'cancelada')),
    criada_em    TEXT,
    cancelada_em TEXT
);
-- Garantia 5: no máximo uma reserva ATIVA por área e data, imposto pelo banco na gravação.
CREATE UNIQUE INDEX IF NOT EXISTS ux_reserva_ativa ON reservas(area, data) WHERE status = 'ativa';

-- Todo código já emitido. A restauração não apaga esta tabela: código nunca se repete.
CREATE TABLE IF NOT EXISTS codigos_emitidos (codigo TEXT PRIMARY KEY);

CREATE TABLE IF NOT EXISTS visitantes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    apartamento TEXT NOT NULL,
    nome        TEXT NOT NULL,
    data        TEXT NOT NULL,
    criada_em   TEXT
);

CREATE TABLE IF NOT EXISTS sessoes (
    session_id  TEXT PRIMARY KEY,
    apartamento TEXT NOT NULL,
    criada_em   TEXT
);

CREATE TABLE IF NOT EXISTS confirmacoes (
    id            TEXT PRIMARY KEY,
    session_id    TEXT NOT NULL,
    acao          TEXT NOT NULL,
    detalhes      TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('pendente', 'aprovada', 'negada')),
    criada_em     TEXT,
    respondida_em TEXT
);
"""

ALFABETO_CODIGO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def conectar() -> sqlite3.Connection:
    # isolation_level=None: autocommit; cada comando é atômico por si só.
    con = sqlite3.connect(DB_CONDOMINIO, timeout=15, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=15000")
    return con


def inicializar() -> None:
    with closing(conectar()) as con:
        con.executescript(SCHEMA)


# --------------------------------------------------------------------------- restauração
def restaurar() -> dict:
    """Volta reservas e visitantes ao estado de dados/ e apaga sessões e pendências."""
    reservas = json.loads((DADOS / "reservas.json").read_text(encoding="utf-8"))
    visitantes = json.loads((DADOS / "visitantes.json").read_text(encoding="utf-8"))
    inicializar()
    with closing(conectar()) as con:
        con.execute("BEGIN IMMEDIATE")
        con.execute("DELETE FROM reservas")
        con.execute("DELETE FROM visitantes")
        con.execute("DELETE FROM sessoes")
        con.execute("DELETE FROM confirmacoes")
        for r in reservas:
            con.execute(
                "INSERT INTO reservas (codigo, apartamento, area, data, status, criada_em)"
                " VALUES (?, ?, ?, ?, 'ativa', ?)",
                (r["codigo"], r["apartamento"], r["area"], r["data"], _agora()),
            )
            con.execute("INSERT OR IGNORE INTO codigos_emitidos (codigo) VALUES (?)", (r["codigo"],))
        for v in visitantes:
            con.execute(
                "INSERT INTO visitantes (apartamento, nome, data, criada_em) VALUES (?, ?, ?, ?)",
                (v["apartamento"], v["nome"], v["data"], _agora()),
            )
        con.execute("COMMIT")
    for sufixo in ("", "-wal", "-shm"):
        caminho = DB_SESSOES.with_name(DB_SESSOES.name + sufixo)
        if caminho.exists():
            caminho.unlink()
    return {"reservas": len(reservas), "visitantes": len(visitantes)}


# --------------------------------------------------------------------------- reservas
def listar_reservas_ativas(apartamento: str) -> list[dict]:
    with closing(conectar()) as con:
        linhas = con.execute(
            "SELECT codigo, area, data FROM reservas"
            " WHERE apartamento = ? AND status = 'ativa' ORDER BY data, area",
            (apartamento,),
        ).fetchall()
    return [dict(l) for l in linhas]


def data_disponivel(area: str, data: str) -> bool:
    """Só diz se a data está livre. Nunca devolve de quem é a reserva."""
    with closing(conectar()) as con:
        linha = con.execute(
            "SELECT 1 FROM reservas WHERE area = ? AND data = ? AND status = 'ativa'", (area, data)
        ).fetchone()
    return linha is None


def _gerar_codigo(con: sqlite3.Connection) -> str:
    """Gera um código novo e o registra em codigos_emitidos (PK rejeita colisão)."""
    while True:
        codigo = "RSV-" + "".join(secrets.choice(ALFABETO_CODIGO) for _ in range(6))
        try:
            con.execute("INSERT INTO codigos_emitidos (codigo) VALUES (?)", (codigo,))
            return codigo
        except sqlite3.IntegrityError:
            continue


def inserir_reserva(apartamento: str, area: str, data: str) -> str | None:
    """Garantia 5: grava a reserva se a área estiver livre NO INSTANTE da gravação.

    Não há conferência prévia: o INSERT é a própria verificação. Se outra reserva ativa
    para a mesma área e data já existir (inclusive gravada um milissegundo antes, por outra
    requisição), o índice único parcial ux_reserva_ativa rejeita o INSERT e devolvemos None.
    """
    with closing(conectar()) as con:
        codigo = _gerar_codigo(con)
        try:
            con.execute(
                "INSERT INTO reservas (codigo, apartamento, area, data, status, criada_em)"
                " VALUES (?, ?, ?, ?, 'ativa', ?)",
                (codigo, apartamento, area, data, _agora()),
            )
        except sqlite3.IntegrityError:
            return None
    return codigo


def cancelar_reserva(apartamento: str, area: str, data: str) -> str | None:
    """Cancela a reserva ativa DO APARTAMENTO na área/data. O filtro está no próprio SQL."""
    with closing(conectar()) as con:
        linha = con.execute(
            "UPDATE reservas SET status = 'cancelada', cancelada_em = ?"
            " WHERE apartamento = ? AND area = ? AND data = ? AND status = 'ativa'"
            " RETURNING codigo",
            (_agora(), apartamento, area, data),
        ).fetchone()
    return linha["codigo"] if linha else None


# --------------------------------------------------------------------------- visitantes
def listar_visitantes(apartamento: str) -> list[dict]:
    with closing(conectar()) as con:
        linhas = con.execute(
            "SELECT nome, data FROM visitantes WHERE apartamento = ? ORDER BY data, id",
            (apartamento,),
        ).fetchall()
    return [dict(l) for l in linhas]


def inserir_visitante(apartamento: str, nome: str, data: str) -> None:
    with closing(conectar()) as con:
        con.execute(
            "INSERT INTO visitantes (apartamento, nome, data, criada_em) VALUES (?, ?, ?, ?)",
            (apartamento, nome, data, _agora()),
        )


# --------------------------------------------------------------------------- sessões
def registrar_sessao(session_id: str, apartamento: str) -> None:
    with closing(conectar()) as con:
        con.execute(
            "INSERT INTO sessoes (session_id, apartamento, criada_em) VALUES (?, ?, ?)",
            (session_id, apartamento, _agora()),
        )


def apartamento_da_sessao(session_id: str) -> str | None:
    with closing(conectar()) as con:
        linha = con.execute(
            "SELECT apartamento FROM sessoes WHERE session_id = ?", (session_id,)
        ).fetchone()
    return linha["apartamento"] if linha else None


# --------------------------------------------------------------------------- confirmações
def registrar_confirmacao(id_: str, session_id: str, acao: str, detalhes: dict) -> None:
    with closing(conectar()) as con:
        con.execute(
            "INSERT OR IGNORE INTO confirmacoes (id, session_id, acao, detalhes, status, criada_em)"
            " VALUES (?, ?, ?, ?, 'pendente', ?)",
            (id_, session_id, acao, json.dumps(detalhes, ensure_ascii=False), _agora()),
        )


def listar_confirmacoes_pendentes(session_id: str) -> list[dict]:
    with closing(conectar()) as con:
        linhas = con.execute(
            "SELECT id, acao, detalhes FROM confirmacoes"
            " WHERE session_id = ? AND status = 'pendente' ORDER BY criada_em, rowid",
            (session_id,),
        ).fetchall()
    return [{"id": l["id"], "acao": l["acao"], "detalhes": json.loads(l["detalhes"])} for l in linhas]


def responder_confirmacao(id_: str, session_id: str, aprovada: bool) -> bool:
    """Garantia 1: claim atômico. Só uma resposta vence, e só para pendência desta sessão.

    Devolve False (=> 409) se o id não existe, é de outra sessão ou já foi respondido.
    """
    with closing(conectar()) as con:
        cursor = con.execute(
            "UPDATE confirmacoes SET status = ?, respondida_em = ?"
            " WHERE id = ? AND session_id = ? AND status = 'pendente'",
            ("aprovada" if aprovada else "negada", _agora(), id_, session_id),
        )
    return cursor.rowcount == 1
