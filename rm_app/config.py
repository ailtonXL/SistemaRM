"""Configuração lida de variáveis de ambiente (.env)."""
from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv é opcional
    pass

RAIZ = Path(__file__).resolve().parent.parent


def _bool(valor: str | None, padrao: bool = False) -> bool:
    if valor is None:
        return padrao
    return valor.strip().lower() in {"1", "true", "sim", "yes", "on"}


def carregar() -> dict:
    return {
        "SECRET_KEY": os.getenv("SECRET_KEY", "troque-esta-chave-em-producao"),
        "DATABASE": os.getenv("DATABASE_PATH", str(RAIZ / "instance" / "rm.sqlite3")),
        "APP_BASE_URL": os.getenv("APP_BASE_URL", "http://localhost:5000").rstrip("/"),
        # Domínios aceitos no login, separados por vírgula (ex.: "empresa.com.br,empresa.com")
        "DOMINIOS_PERMITIDOS": [
            d.strip().lower().lstrip("@")
            for d in os.getenv("ALLOWED_EMAIL_DOMAINS", "empresa.com.br").split(",")
            if d.strip()
        ],
        "TOKEN_VALIDADE_HORAS": int(os.getenv("TOKEN_VALIDADE_HORAS", "48")),
        # E-mail: sem SMTP_HOST, as mensagens são gravadas em OUTBOX_DIR (modo desenvolvimento)
        "SMTP_HOST": os.getenv("SMTP_HOST", ""),
        "SMTP_PORT": int(os.getenv("SMTP_PORT", "587")),
        "SMTP_USER": os.getenv("SMTP_USER", ""),
        "SMTP_PASSWORD": os.getenv("SMTP_PASSWORD", ""),
        "SMTP_STARTTLS": _bool(os.getenv("SMTP_STARTTLS"), True),
        "SMTP_SSL": _bool(os.getenv("SMTP_SSL"), False),
        "SMTP_REMETENTE": os.getenv("SMTP_REMETENTE", "Sistema de RM <rm@empresa.com.br>"),
        "OUTBOX_DIR": os.getenv("OUTBOX_DIR", str(RAIZ / "instance" / "outbox")),
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": _bool(os.getenv("SESSION_COOKIE_SECURE"), False),
        "PERMANENT_SESSION_LIFETIME": int(os.getenv("SESSAO_VALIDADE_SEGUNDOS", str(8 * 3600))),
    }
