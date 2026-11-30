"""Conexão SQLite, transações e migrations."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from flask import current_app, g

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def _conectar(caminho: str) -> sqlite3.Connection:
    conn = sqlite3.connect(caminho, isolation_level=None)  # transações explícitas
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    if caminho != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    return conn


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = _conectar(current_app.config["DATABASE"])
    return g.db


def fechar_db(_exc=None) -> None:
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


@contextmanager
def transacao():
    """BEGIN IMMEDIATE ... COMMIT, com rollback em caso de erro."""
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def aplicar_migrations(caminho: str) -> list[str]:
    conn = _conectar(caminho)
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            " versao TEXT PRIMARY KEY,"
            " aplicada_em TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')))"
        )
        aplicadas = {r["versao"] for r in conn.execute("SELECT versao FROM schema_migrations")}
        novas = []
        for arquivo in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if arquivo.stem in aplicadas:
                continue
            conn.execute("BEGIN")
            try:
                for stmt in arquivo.read_text(encoding="utf-8").split(";"):
                    if stmt.strip():
                        conn.execute(stmt)
                conn.execute("INSERT INTO schema_migrations (versao) VALUES (?)", (arquivo.stem,))
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            novas.append(arquivo.stem)
        return novas
    finally:
        conn.close()
