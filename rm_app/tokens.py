"""Aprovação direta pelo link do e-mail (token único com expiração)."""
from __future__ import annotations

from flask import Blueprint, jsonify, request

from .db import get_db
from .servicos import ErroNegocio, carregar_rm, decidir, validar_token

bp = Blueprint("token", __name__, url_prefix="/api/token")

_CAMPOS_PUBLICOS = ("numero", "criado_em", "data_necessidade", "solicitante", "setor", "centro_custo",
                    "urgencia", "status", "observacao", "itens", "qtd_itens", "tipo", "numero_os",
                    "numero_po", "aplicacao", "local", "maquina", "equipamento")


@bp.errorhandler(ErroNegocio)
def tratar_erro(e: ErroNegocio):
    return jsonify(erro=e.mensagem), e.status


def _contexto(token: str):
    t = validar_token(token)
    rm = carregar_rm(t["requisicao_id"])
    if rm["status"] != "pendente":
        raise ErroNegocio("Esta RM já foi decidida.", 410)
    gestor = get_db().execute(
        "SELECT nome FROM usuarios WHERE id = ? AND ativo = 1 AND perfil = 'aprovador'", (t["destinatario_id"],)
    ).fetchone()
    if gestor is None:  # perdeu o cargo de Aprovador depois que o e-mail foi enviado
        raise ErroNegocio("Somente usuários com cargo de Aprovador podem decidir RMs.", 403)
    return t, rm, gestor


@bp.get("/<token>")
def ver(token: str):
    t, rm, gestor = _contexto(token)
    return jsonify(
        rm={k: rm[k] for k in _CAMPOS_PUBLICOS},
        aprovador=gestor["nome"],
        expira_em=t["expira_em"],
    )


def _decidir(token: str, aprovar: bool):
    t, rm, _ = _contexto(token)
    motivo = (request.get_json(silent=True) or {}).get("motivo")
    final = decidir(rm["id"], t["destinatario_id"], aprovar, motivo, via="link do e-mail")
    return jsonify(rm={k: final[k] for k in _CAMPOS_PUBLICOS + ("motivo_reprovacao", "aprovador")})


@bp.post("/<token>/aprovar")
def aprovar(token: str):
    return _decidir(token, True)


@bp.post("/<token>/reprovar")
def reprovar(token: str):
    return _decidir(token, False)
