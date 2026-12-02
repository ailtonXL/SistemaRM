"""API de Requisições de Materiais."""
from __future__ import annotations

from datetime import date

from flask import Blueprint, Response, g, jsonify, request

from .auth import login_obrigatorio
from .db import get_db, transacao
from .servicos import (STATUS, ErroNegocio, alterar_numero, carregar_rm, criar_rm, decidir,
                       proximo_numero, serializar_resumo)

bp = Blueprint("rms", __name__, url_prefix="/api")

_ORDEM_URGENCIA = "CASE r.urgencia WHEN 'critica' THEN 0 WHEN 'alta' THEN 1 ELSE 2 END"


@bp.errorhandler(ErroNegocio)
def tratar_erro(e: ErroNegocio):
    return jsonify(erro=e.mensagem), e.status


def _visibilidade(u) -> tuple[str, list]:
    """Quem vê o quê:
    - todos: RMs do próprio setor e as que criaram;
    - aprovador: todas as RMs;
    - almoxarifado: também todas as RMs aprovadas (fase 2).
    """
    partes = ["r.setor_id = ?", "r.solicitante_id = ?"]
    params: list = [u["setor_id"] or -1, u["id"]]
    if u["perfil"] == "aprovador":
        partes.append("1 = 1")
    if u["perfil"] == "almoxarifado":
        partes.append("r.status = 'aprovada'")
    return "(" + " OR ".join(partes) + ")", params


def _pode_decidir(u, rm: dict) -> bool:
    """Somente o cargo Aprovador decide, em qualquer setor — nunca a própria RM."""
    return u["perfil"] == "aprovador" and rm["solicitante_id"] != u["id"]


_SELECT_RESUMO = """
    SELECT r.*, s.nome AS setor_nome, us.nome AS solicitante_nome, ua.nome AS aprovador_nome,
           (SELECT COUNT(*) FROM itens_requisicao i WHERE i.requisicao_id = r.id) AS qtd_itens
      FROM requisicoes r
      JOIN setores s   ON s.id = r.setor_id
      JOIN usuarios us ON us.id = r.solicitante_id
 LEFT JOIN usuarios ua ON ua.id = r.aprovador_id
"""


@bp.get("/setores")
@login_obrigatorio()
def listar_setores():
    rows = get_db().execute(
        """SELECT s.id, s.nome, s.centro_custo, u.nome AS gestor
             FROM setores s LEFT JOIN usuarios u ON u.id = s.gestor_id ORDER BY s.nome""")
    return jsonify(setores=[dict(r) for r in rows])


@bp.get("/catalogos")
@login_obrigatorio()
def listar_catalogos():
    conn = get_db()
    return jsonify({nome: [dict(r) for r in conn.execute(f"SELECT id, codigo, nome FROM {nome} ORDER BY codigo")]
                    for nome in ("locais", "maquinas", "equipamentos")})


@bp.post("/rms")
@login_obrigatorio("solicitante", "aprovador")
def nova_rm():
    rm_id = criar_rm(g.usuario, request.get_json(silent=True) or {})
    return jsonify(rm=carregar_rm(rm_id)), 201


def _pode_alterar_numero(u, rm: dict) -> bool:
    """Aprovadores corrigem o número de qualquer RM; o solicitante, só da sua e enquanto pendente."""
    if u["perfil"] == "aprovador":
        return True
    return u["perfil"] == "solicitante" and rm["solicitante_id"] == u["id"] and rm["status"] == "pendente"


@bp.get("/rms/proximo-numero")
@login_obrigatorio("solicitante", "aprovador")
def sugerir_numero():
    with transacao() as conn:  # só consulta: não reserva o número
        numero = proximo_numero(conn, consumir=False)
    return jsonify(numero=numero)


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
    rows = get_db().execute(
        f"""{_SELECT_RESUMO}
             WHERE r.status = 'pendente' AND r.solicitante_id != ?
             ORDER BY {_ORDEM_URGENCIA}, r.data_necessidade, r.id""",
        (g.usuario["id"],),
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
    rm["pode_alterar_numero"] = _pode_alterar_numero(g.usuario, rm)
    return jsonify(rm=rm)


@bp.get("/rms/<int:rm_id>/pdf")
@login_obrigatorio()
def baixar_pdf(rm_id: int):
    """Formulário em papel preenchido — disponível somente depois da aprovação."""
    from .pdf import gerar_pdf_rm, nome_arquivo

    rm = _rm_visivel(rm_id)
    if rm["status"] != "aprovada":
        raise ErroNegocio("O formulário fica disponível para download depois que a RM for aprovada.", 409)
    modo = "inline" if request.args.get("ver") else "attachment"
    return Response(gerar_pdf_rm(rm), mimetype="application/pdf", headers={
        "Content-Disposition": f'{modo}; filename="{nome_arquivo(rm)}"',
        "Cache-Control": "no-store",
    })


@bp.patch("/rms/<int:rm_id>/numero")
@login_obrigatorio("solicitante", "aprovador")
def mudar_numero(rm_id: int):
    rm = _rm_visivel(rm_id)
    if not _pode_alterar_numero(g.usuario, rm):
        raise ErroNegocio("Você não pode alterar o número desta RM.", 403)
    novo = (request.get_json(silent=True) or {}).get("numero")
    rm = alterar_numero(rm_id, g.usuario, novo)
    rm["pode_decidir"] = rm["status"] == "pendente" and _pode_decidir(g.usuario, rm)
    rm["pode_alterar_numero"] = _pode_alterar_numero(g.usuario, rm)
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
