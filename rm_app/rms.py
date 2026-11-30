"""API de Requisições de Materiais."""
from __future__ import annotations

from datetime import date

from flask import Blueprint, g, jsonify, request

from .auth import login_obrigatorio, setores_geridos
from .db import get_db
from .servicos import STATUS, ErroNegocio, carregar_rm, criar_rm, decidir, serializar_resumo

bp = Blueprint("rms", __name__, url_prefix="/api")

_ORDEM_URGENCIA = "CASE r.urgencia WHEN 'critica' THEN 0 WHEN 'alta' THEN 1 ELSE 2 END"


@bp.errorhandler(ErroNegocio)
def tratar_erro(e: ErroNegocio):
    return jsonify(erro=e.mensagem), e.status


def _visibilidade(u) -> tuple[str, list]:
    """Quem vê o quê:
    - todos: RMs do próprio setor e as que criaram;
    - aprovador: também as RMs dos setores que gere;
    - almoxarifado: também todas as RMs aprovadas (fase 2).
    """
    partes = ["r.setor_id = ?", "r.solicitante_id = ?"]
    params: list = [u["setor_id"] or -1, u["id"]]
    geridos = setores_geridos(u["id"])
    if u["perfil"] == "aprovador" and geridos:
        partes.append(f"r.setor_id IN ({','.join('?' * len(geridos))})")
        params += geridos
    if u["perfil"] == "almoxarifado":
        partes.append("r.status = 'aprovada'")
    return "(" + " OR ".join(partes) + ")", params


def _pode_decidir(u, rm: dict) -> bool:
    return (u["perfil"] == "aprovador"
            and rm["setor_id"] in setores_geridos(u["id"])
            and rm["solicitante_id"] != u["id"])


_SELECT_RESUMO = """
    SELECT r.*, s.nome AS setor_nome, us.nome AS solicitante_nome,
           (SELECT COUNT(*) FROM itens_requisicao i WHERE i.requisicao_id = r.id) AS qtd_itens
      FROM requisicoes r
      JOIN setores s   ON s.id = r.setor_id
      JOIN usuarios us ON us.id = r.solicitante_id
"""


@bp.get("/setores")
@login_obrigatorio()
def listar_setores():
    rows = get_db().execute(
        """SELECT s.id, s.nome, s.centro_custo, u.nome AS gestor
             FROM setores s LEFT JOIN usuarios u ON u.id = s.gestor_id ORDER BY s.nome""")
    return jsonify(setores=[dict(r) for r in rows])


@bp.post("/rms")
@login_obrigatorio("solicitante", "aprovador")
def nova_rm():
    rm_id = criar_rm(g.usuario, request.get_json(silent=True) or {})
    return jsonify(rm=carregar_rm(rm_id)), 201


@bp.get("/rms")
@login_obrigatorio()
def listar_rms():
    filtro, params = _visibilidade(g.usuario)
    where = [filtro]

    status = request.args.get("status", "").lower()
    if status:
        if status not in STATUS:
            raise ErroNegocio("Status inválido.")
        where.append("r.status = ?")
        params.append(status)

    numero = request.args.get("numero", "").strip()
    if numero:
        where.append("r.numero_rm LIKE ?")
        params.append(f"%{numero.upper()}%")

    for nome, op in (("de", ">="), ("ate", "<=")):
        valor = request.args.get(nome, "").strip()
        if valor:
            try:
                date.fromisoformat(valor)
            except ValueError:
                raise ErroNegocio(f"Data '{nome}' inválida.")
            where.append(f"substr(r.criado_em, 1, 10) {op} ?")
            params.append(valor)

    setor_id = request.args.get("setor_id", "").strip()
    if setor_id.isdigit():
        where.append("r.setor_id = ?")
        params.append(int(setor_id))

    limite_txt = request.args.get("limite", "100")
    limite = min(max(int(limite_txt), 1), 500) if limite_txt.isdigit() else 100
    rows = get_db().execute(
        f"{_SELECT_RESUMO} WHERE {' AND '.join(where)} ORDER BY r.id DESC LIMIT ?",
        (*params, limite),
    )
    return jsonify(rms=[serializar_resumo(r) for r in rows])


@bp.get("/rms/fila")
@login_obrigatorio("aprovador")
def fila_aprovacao():
    geridos = setores_geridos(g.usuario["id"])
    if not geridos:
        return jsonify(rms=[])
    rows = get_db().execute(
        f"""{_SELECT_RESUMO}
             WHERE r.status = 'pendente' AND r.solicitante_id != ?
               AND r.setor_id IN ({','.join('?' * len(geridos))})
             ORDER BY {_ORDEM_URGENCIA}, r.data_necessidade, r.id""",
        (g.usuario["id"], *geridos),
    )
    return jsonify(rms=[serializar_resumo(r) for r in rows])


def _rm_visivel(rm_id: int) -> dict:
    filtro, params = _visibilidade(g.usuario)
    ok = get_db().execute(
        f"SELECT 1 FROM requisicoes r WHERE r.id = ? AND {filtro}", (rm_id, *params)
    ).fetchone()
    rm = carregar_rm(rm_id) if ok else None
    if rm is None:
        raise ErroNegocio("RM não encontrada.", 404)
    return rm


@bp.get("/rms/<int:rm_id>")
@login_obrigatorio()
def detalhe_rm(rm_id: int):
    rm = _rm_visivel(rm_id)
    rm["pode_decidir"] = rm["status"] == "pendente" and _pode_decidir(g.usuario, rm)
    return jsonify(rm=rm)


def _decidir_logado(rm_id: int, aprovar: bool):
    rm = _rm_visivel(rm_id)
    if not _pode_decidir(g.usuario, rm):
        raise ErroNegocio("Você não pode decidir esta RM.", 403)
    motivo = (request.get_json(silent=True) or {}).get("motivo")
    return jsonify(rm=decidir(rm_id, g.usuario["id"], aprovar, motivo, via="sistema"))


@bp.patch("/rms/<int:rm_id>/aprovar")
@login_obrigatorio("aprovador")
def aprovar_rm(rm_id: int):
    return _decidir_logado(rm_id, True)


@bp.patch("/rms/<int:rm_id>/reprovar")
@login_obrigatorio("aprovador")
def reprovar_rm(rm_id: int):
    return _decidir_logado(rm_id, False)
