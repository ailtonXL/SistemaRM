"""Regras de negócio: criação de RM, numeração, decisão, auditoria e notificações."""
from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import date, datetime, timedelta, timezone

from flask import current_app, render_template

from . import emails
from .db import get_db, transacao

log = logging.getLogger(__name__)

URGENCIAS = {"normal": "Normal", "alta": "Alta", "critica": "Crítica"}
UNIDADES = ("UN", "CX", "KG", "L")
STATUS = {"pendente": "Pendente", "aprovada": "Aprovada", "reprovada": "Reprovada"}
MAX_ITENS = 100


class ErroNegocio(Exception):
    def __init__(self, mensagem: str, status: int = 400):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status = status


def agora_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def registrar_historico(conn, rm_id: int, usuario_id: int | None, acao: str, detalhe: str | None = None):
    conn.execute(
        "INSERT INTO historico_requisicao (requisicao_id, usuario_id, acao, detalhe, criado_em) VALUES (?,?,?,?,?)",
        (rm_id, usuario_id, acao, detalhe, agora_iso()),
    )


# ---------------------------------------------------------------- validação

def validar_payload_rm(dados: dict) -> dict:
    erros: list[str] = []

    try:
        setor_id = int(dados.get("setor_id"))
    except (TypeError, ValueError):
        setor_id = None
        erros.append("Selecione o setor / centro de custo.")

    urgencia = str(dados.get("urgencia", "")).lower()
    if urgencia not in URGENCIAS:
        erros.append("Urgência inválida (use Normal, Alta ou Crítica).")

    data_txt = str(dados.get("data_necessidade", "")).strip()
    try:
        data_nec = date.fromisoformat(data_txt)
        if data_nec < date.today():
            erros.append("A data de necessidade não pode estar no passado.")
    except ValueError:
        erros.append("Informe uma data de necessidade válida.")

    observacao = str(dados.get("observacao") or "").strip()[:1000] or None

    itens_brutos = dados.get("itens")
    itens: list[dict] = []
    if not isinstance(itens_brutos, list) or not itens_brutos:
        erros.append("Adicione pelo menos um item.")
    elif len(itens_brutos) > MAX_ITENS:
        erros.append(f"Máximo de {MAX_ITENS} itens por RM.")
    else:
        for n, item in enumerate(itens_brutos, start=1):
            if not isinstance(item, dict):
                erros.append(f"Item {n}: formato inválido.")
                continue
            descricao = str(item.get("descricao", "")).strip()
            codigo = str(item.get("codigo") or "").strip()[:50] or None
            unidade = str(item.get("unidade", "")).upper()
            finalidade = str(item.get("finalidade") or "").strip()[:500] or None
            try:
                quantidade = float(str(item.get("quantidade", "")).replace(",", "."))
            except ValueError:
                quantidade = 0
            if not descricao:
                erros.append(f"Item {n}: informe a descrição do material.")
            if not (0 < quantidade < 1_000_000):
                erros.append(f"Item {n}: quantidade deve ser maior que zero.")
            if unidade not in UNIDADES:
                erros.append(f"Item {n}: unidade inválida (UN, CX, KG ou L).")
            itens.append(
                {"codigo": codigo, "descricao": descricao[:300], "quantidade": quantidade,
                 "unidade": unidade, "finalidade": finalidade}
            )

    if erros:
        raise ErroNegocio(" ".join(erros), 422)
    return {"setor_id": setor_id, "urgencia": urgencia, "data_necessidade": data_txt,
            "observacao": observacao, "itens": itens}


# ---------------------------------------------------------------- criação

def proximo_numero(conn) -> str:
    ano = datetime.now(timezone.utc).year
    seq = conn.execute(
        "INSERT INTO sequencia_rm (ano, ultimo) VALUES (?, 1) "
        "ON CONFLICT(ano) DO UPDATE SET ultimo = ultimo + 1 RETURNING ultimo",
        (ano,),
    ).fetchone()[0]
    return f"RM-{ano}-{seq:04d}"


def criar_rm(solicitante, dados: dict) -> int:
    payload = validar_payload_rm(dados)
    conn = get_db()
    setor = conn.execute("SELECT * FROM setores WHERE id = ?", (payload["setor_id"],)).fetchone()
    if setor is None:
        raise ErroNegocio("Setor não encontrado.", 422)

    with transacao() as conn:
        numero = proximo_numero(conn)
        rm_id = conn.execute(
            """INSERT INTO requisicoes (numero_rm, solicitante_id, setor_id, data_necessidade,
                                        urgencia, observacao, criado_em)
               VALUES (?,?,?,?,?,?,?)""",
            (numero, solicitante["id"], setor["id"], payload["data_necessidade"],
             payload["urgencia"], payload["observacao"], agora_iso()),
        ).lastrowid
        conn.executemany(
            """INSERT INTO itens_requisicao (requisicao_id, codigo, descricao_material,
                                             quantidade, unidade, justificativa)
               VALUES (?,?,?,?,?,?)""",
            [(rm_id, i["codigo"], i["descricao"], i["quantidade"], i["unidade"], i["finalidade"])
             for i in payload["itens"]],
        )
        registrar_historico(conn, rm_id, solicitante["id"], "criada",
                            f"{len(payload['itens'])} item(ns) — urgência {URGENCIAS[payload['urgencia']]}")

    notificar_gestor(rm_id)
    return rm_id


# ---------------------------------------------------------------- leitura

def carregar_rm(rm_id: int, completa: bool = True) -> dict | None:
    conn = get_db()
    r = conn.execute(
        """SELECT r.*, s.nome AS setor_nome, s.centro_custo, s.gestor_id,
                  us.nome AS solicitante_nome, us.email_corporativo AS solicitante_email,
                  ua.nome AS aprovador_nome,
                  (SELECT COUNT(*) FROM itens_requisicao i WHERE i.requisicao_id = r.id) AS qtd_itens
             FROM requisicoes r
             JOIN setores s   ON s.id = r.setor_id
             JOIN usuarios us ON us.id = r.solicitante_id
        LEFT JOIN usuarios ua ON ua.id = r.aprovador_id
            WHERE r.id = ?""",
        (rm_id,),
    ).fetchone()
    if r is None:
        return None
    rm = serializar_resumo(r)
    rm.update({
        "setor_id": r["setor_id"],
        "gestor_id": r["gestor_id"],
        "solicitante_id": r["solicitante_id"],
        "solicitante_email": r["solicitante_email"],
        "centro_custo": r["centro_custo"],
        "observacao": r["observacao"],
        "motivo_reprovacao": r["motivo_reprovacao"],
        "aprovador": r["aprovador_nome"],
        "decidido_em": r["decidido_em"],
    })
    if completa:
        rm["itens"] = [
            {"codigo": i["codigo"], "descricao": i["descricao_material"], "quantidade": i["quantidade"],
             "unidade": i["unidade"], "finalidade": i["justificativa"]}
            for i in conn.execute(
                "SELECT * FROM itens_requisicao WHERE requisicao_id = ? ORDER BY id", (rm_id,))
        ]
        rm["historico"] = [
            {"acao": h["acao"], "detalhe": h["detalhe"], "usuario": h["nome"], "em": h["criado_em"]}
            for h in conn.execute(
                """SELECT h.*, u.nome FROM historico_requisicao h
                   LEFT JOIN usuarios u ON u.id = h.usuario_id
                   WHERE h.requisicao_id = ? ORDER BY h.id""", (rm_id,))
        ]
    return rm


def serializar_resumo(r) -> dict:
    return {
        "id": r["id"],
        "numero": r["numero_rm"],
        "criado_em": r["criado_em"],
        "data_necessidade": r["data_necessidade"],
        "solicitante": r["solicitante_nome"],
        "setor": r["setor_nome"],
        "qtd_itens": r["qtd_itens"],
        "urgencia": r["urgencia"],
        "status": r["status"],
    }


# ---------------------------------------------------------------- decisão

def decidir(rm_id: int, aprovador_id: int, aprovar: bool, motivo: str | None, via: str) -> dict:
    motivo = (motivo or "").strip()[:1000]
    if not aprovar and len(motivo) < 5:
        raise ErroNegocio("Informe a justificativa da reprovação (mínimo 5 caracteres).", 422)

    novo_status = "aprovada" if aprovar else "reprovada"
    with transacao() as conn:
        cur = conn.execute(
            """UPDATE requisicoes
                  SET status = ?, aprovador_id = ?, motivo_reprovacao = ?, decidido_em = ?
                WHERE id = ? AND status = 'pendente'""",
            (novo_status, aprovador_id, None if aprovar else motivo, agora_iso(), rm_id),
        )
        if cur.rowcount == 0:
            raise ErroNegocio("Esta RM já foi decidida anteriormente.", 409)
        # Qualquer token ainda aberto para esta RM deixa de valer.
        conn.execute(
            "UPDATE tokens_aprovacao SET usado = 1, usado_em = COALESCE(usado_em, ?) "
            "WHERE requisicao_id = ? AND usado = 0",
            (agora_iso(), rm_id),
        )
        detalhe = f"via {via}" + ("" if aprovar else f" — motivo: {motivo}")
        registrar_historico(conn, rm_id, aprovador_id, novo_status, detalhe)

    notificar_solicitante(rm_id)
    return carregar_rm(rm_id)


# ---------------------------------------------------------------- tokens

def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def gerar_token(conn, rm_id: int, destinatario_id: int) -> str:
    token = secrets.token_urlsafe(32)
    horas = current_app.config["TOKEN_VALIDADE_HORAS"]
    expira = (datetime.now(timezone.utc) + timedelta(hours=horas)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        "INSERT INTO tokens_aprovacao (requisicao_id, destinatario_id, token_hash, expira_em) VALUES (?,?,?,?)",
        (rm_id, destinatario_id, hash_token(token), expira),
    )
    return token


def validar_token(token: str):
    """Retorna a linha do token se válido; senão levanta ErroNegocio com o motivo."""
    if not token or len(token) > 200:
        raise ErroNegocio("Link de aprovação inválido.", 404)
    t = get_db().execute(
        "SELECT * FROM tokens_aprovacao WHERE token_hash = ?", (hash_token(token),)
    ).fetchone()
    if t is None:
        raise ErroNegocio("Link de aprovação inválido.", 404)
    if t["usado"]:
        raise ErroNegocio("Este link já foi utilizado ou a RM já foi decidida.", 410)
    if t["expira_em"] <= agora_iso():
        raise ErroNegocio("Este link expirou. Acesse o sistema para analisar a RM.", 410)
    return t


# ---------------------------------------------------------------- notificações

def _formatar_qtd(valor: float) -> str:
    return f"{valor:,.3f}".rstrip("0").rstrip(".").replace(",", "X").replace(".", ",").replace("X", ".")


def _contexto_email(rm: dict) -> dict:
    return {"rm": rm, "urgencias": URGENCIAS, "status_nomes": STATUS, "fmt_qtd": _formatar_qtd,
            "base_url": current_app.config["APP_BASE_URL"],
            "data_br": lambda iso: f"{iso[8:10]}/{iso[5:7]}/{iso[0:4]}" if iso else ""}


def notificar_gestor(rm_id: int) -> None:
    rm = carregar_rm(rm_id)
    conn = get_db()
    gestor = conn.execute(
        "SELECT id, nome, email_corporativo FROM usuarios WHERE id = ? AND ativo = 1", (rm["gestor_id"],)
    ).fetchone() if rm["gestor_id"] else None

    if gestor is None:
        with transacao() as c:
            registrar_historico(c, rm_id, None, "alerta", "Setor sem gestor ativo cadastrado — e-mail não enviado.")
        return
    if gestor["id"] == rm["solicitante_id"]:
        # Ninguém aprova a própria requisição: o link não é gerado.
        with transacao() as c:
            registrar_historico(c, rm_id, None, "alerta",
                                "Solicitante é o gestor do setor — requer aprovação de outro gestor/diretor.")
        return

    with transacao() as c:
        token = gerar_token(c, rm_id, gestor["id"])
    link = f"{current_app.config['APP_BASE_URL']}/rm/analisar/{token}"
    assunto = (f"[{rm['numero']}] Nova Requisição de Material - {rm['setor']} "
               f"(Urgência: {URGENCIAS[rm['urgencia']]})")
    html = render_template("email/aprovacao.html", gestor=gestor, link=link,
                           validade=current_app.config["TOKEN_VALIDADE_HORAS"], **_contexto_email(rm))
    _enviar_e_auditar(rm_id, gestor["email_corporativo"], assunto, html, f"e-mail de aprovação enviado a {gestor['nome']}")


def notificar_solicitante(rm_id: int) -> None:
    rm = carregar_rm(rm_id)
    assunto = f"[{rm['numero']}] Sua requisição foi {STATUS[rm['status']].lower()}"
    html = render_template("email/resultado.html", **_contexto_email(rm))
    _enviar_e_auditar(rm_id, rm["solicitante_email"], assunto, html, "solicitante notificado da decisão")


def _enviar_e_auditar(rm_id: int, para: str, assunto: str, html: str, descricao: str) -> None:
    try:
        emails.enviar(para, assunto, html)
        acao, detalhe = "email", descricao
    except Exception as exc:  # e-mail nunca deve derrubar a operação principal
        log.exception("Falha ao enviar e-mail da RM %s", rm_id)
        acao, detalhe = "falha_email", f"Falha ao enviar e-mail para {para}: {exc.__class__.__name__}"
    with transacao() as c:
        registrar_historico(c, rm_id, None, acao, detalhe)
