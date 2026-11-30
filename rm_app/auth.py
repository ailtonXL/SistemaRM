"""Login com e-mail corporativo, sessão e controle de acesso por perfil."""
from __future__ import annotations

from functools import wraps

from flask import Blueprint, current_app, g, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

PERFIS = ("solicitante", "aprovador", "almoxarifado")
# Hash fixo usado quando o e-mail não existe, para o tempo de resposta não revelar contas.
_HASH_FALSO = generate_password_hash("senha-inexistente")


def hash_senha(senha: str) -> str:
    return generate_password_hash(senha)


def dominio_permitido(email: str) -> bool:
    if "@" not in email:
        return False
    dominio = email.rsplit("@", 1)[1].lower()
    return dominio in current_app.config["DOMINIOS_PERMITIDOS"]


def usuario_publico(u) -> dict:
    return {
        "id": u["id"],
        "nome": u["nome"],
        "email": u["email_corporativo"],
        "perfil": u["perfil"],
        "setor_id": u["setor_id"],
        "setor": u["setor_nome"],
        "setores_geridos": setores_geridos(u["id"]),
    }


def setores_geridos(usuario_id: int) -> list[int]:
    rows = get_db().execute("SELECT id FROM setores WHERE gestor_id = ?", (usuario_id,))
    return [r["id"] for r in rows]


def carregar_usuario(usuario_id: int):
    return get_db().execute(
        """SELECT u.*, s.nome AS setor_nome
             FROM usuarios u LEFT JOIN setores s ON s.id = u.setor_id
            WHERE u.id = ? AND u.ativo = 1""",
        (usuario_id,),
    ).fetchone()


def login_obrigatorio(*perfis: str):
    """Decorator: exige sessão válida e, opcionalmente, um dos perfis informados."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            uid = session.get("usuario_id")
            usuario = carregar_usuario(uid) if uid else None
            if usuario is None:
                session.clear()
                return jsonify(erro="Faça login para continuar."), 401
            if perfis and usuario["perfil"] not in perfis:
                return jsonify(erro="Seu perfil não tem acesso a este recurso."), 403
            g.usuario = usuario
            return fn(*args, **kwargs)

        return wrapper

    return decorator


@bp.post("/login")
def login():
    dados = request.get_json(silent=True) or {}
    email = str(dados.get("email", "")).strip().lower()
    senha = str(dados.get("senha", ""))

    if not email or not senha:
        return jsonify(erro="Informe e-mail e senha."), 400
    if not dominio_permitido(email):
        dominios = ", ".join("@" + d for d in current_app.config["DOMINIOS_PERMITIDOS"])
        return jsonify(erro=f"Use seu e-mail corporativo ({dominios})."), 400

    u = get_db().execute(
        "SELECT id, senha_hash FROM usuarios WHERE email_corporativo = ? AND ativo = 1", (email,)
    ).fetchone()
    if not check_password_hash(u["senha_hash"] if u else _HASH_FALSO, senha) or u is None:
        return jsonify(erro="E-mail ou senha inválidos."), 401

    session.clear()
    session.permanent = True
    session["usuario_id"] = u["id"]
    return jsonify(usuario=usuario_publico(carregar_usuario(u["id"])))


@bp.post("/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@bp.get("/me")
@login_obrigatorio()
def me():
    return jsonify(usuario=usuario_publico(g.usuario))
