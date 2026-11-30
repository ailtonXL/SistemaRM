"""Testes do fluxo completo e dos cenários de segurança do Sistema de RM."""
from __future__ import annotations

import email
import email.header
import re
from datetime import date, timedelta
from pathlib import Path

import pytest

from rm_app import create_app
from rm_app.db import get_db

SENHA = "Rm@12345"


@pytest.fixture()
def app(tmp_path):
    app = create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "rm.sqlite3"),
        "OUTBOX_DIR": str(tmp_path / "outbox"),
        "SMTP_HOST": "",
        "DOMINIOS_PERMITIDOS": ["empresa.com.br"],
        "APP_BASE_URL": "http://rm.test",
    })
    result = app.test_cli_runner().invoke(args=["seed-demo"])
    assert result.exit_code == 0, result.output
    return app


def cliente(app, login=None):
    c = app.test_client()
    if login:
        r = c.post("/api/auth/login", json={"email": f"{login}@empresa.com.br", "senha": SENHA})
        assert r.status_code == 200, r.json
    return c


def payload(**extra):
    base = {
        "setor_id": 1,  # Manutenção (gestora: Carla)
        "urgencia": "alta",
        "data_necessidade": str(date.today() + timedelta(days=5)),
        "itens": [
            {"codigo": "EPI-01", "descricao": "Luva nitrílica", "quantidade": 10, "unidade": "CX", "finalidade": "EPI"},
            {"descricao": "Graxa", "quantidade": "2,5", "unidade": "KG"},
        ],
    }
    base.update(extra)
    return base


def emails(app):
    pasta = Path(app.config["OUTBOX_DIR"])
    msgs = []
    for f in sorted(pasta.glob("*.eml")):
        m = email.message_from_bytes(f.read_bytes())
        html = next(p for p in m.walk() if p.get_content_type() == "text/html").get_payload(decode=True).decode()
        assunto = str(email.header.make_header(email.header.decode_header(m["Subject"])))
        msgs.append({"para": m["To"], "assunto": assunto, "html": html})
    return msgs


def token_do_email(msg) -> str:
    return re.search(r"/rm/analisar/([\w-]+)", msg["html"]).group(1)


# ------------------------------------------------------------------ autenticação

def test_login_exige_dominio_corporativo(app):
    c = app.test_client()
    r = c.post("/api/auth/login", json={"email": "ana@gmail.com", "senha": SENHA})
    assert r.status_code == 400 and "corporativo" in r.json["erro"]


def test_login_senha_errada(app):
    c = app.test_client()
    r = c.post("/api/auth/login", json={"email": "ana@empresa.com.br", "senha": "x"})
    assert r.status_code == 401


def test_rotas_exigem_login(app):
    c = app.test_client()
    assert c.get("/api/rms").status_code == 401
    assert c.post("/api/rms", json=payload()).status_code == 401


def test_escrita_exige_json(app):
    c = cliente(app, "ana")
    assert c.post("/api/rms", data="setor_id=1").status_code == 415


# ------------------------------------------------------------------ fluxo principal

def test_fluxo_completo_por_token(app):
    ana = cliente(app, "ana")
    r = ana.post("/api/rms", json=payload())
    assert r.status_code == 201
    rm = r.json["rm"]
    ano = date.today().year
    assert rm["numero"] == f"RM-{ano}-0001"
    assert rm["status"] == "pendente" and len(rm["itens"]) == 2
    assert rm["itens"][1]["quantidade"] == 2.5

    msg = emails(app)[0]
    assert msg["para"] == "carla@empresa.com.br"
    assert msg["assunto"] == f"[RM-{ano}-0001] Nova Requisição de Material - Manutenção (Urgência: Alta)"
    assert "Analisar e Autorizar RM" in msg["html"] and "Luva nitrílica" in msg["html"]

    token = token_do_email(msg)
    anon = app.test_client()
    ver = anon.get(f"/api/token/{token}")
    assert ver.status_code == 200 and ver.json["aprovador"] == "Carla Mendes"

    dec = anon.post(f"/api/token/{token}/aprovar", json={})
    assert dec.status_code == 200 and dec.json["rm"]["status"] == "aprovada"

    retorno = emails(app)[-1]
    assert retorno["para"] == "ana@empresa.com.br" and "aprovada" in retorno["assunto"]

    det = ana.get(f"/api/rms/{rm['id']}").json["rm"]
    assert det["aprovador"] == "Carla Mendes"
    acoes = [h["acao"] for h in det["historico"]]
    assert acoes == ["criada", "email", "aprovada", "email"]


def test_numeracao_sequencial(app):
    ana = cliente(app, "ana")
    numeros = [ana.post("/api/rms", json=payload()).json["rm"]["numero"] for _ in range(3)]
    assert [n[-4:] for n in numeros] == ["0001", "0002", "0003"]


def test_reprovacao_logada_exige_justificativa(app):
    rm_id = cliente(app, "ana").post("/api/rms", json=payload()).json["rm"]["id"]
    carla = cliente(app, "carla")
    assert [r["id"] for r in carla.get("/api/rms/fila").json["rms"]] == [rm_id]

    r = carla.patch(f"/api/rms/{rm_id}/reprovar", json={"motivo": ""})
    assert r.status_code == 422

    r = carla.patch(f"/api/rms/{rm_id}/reprovar", json={"motivo": "Há estoque no setor vizinho."})
    assert r.status_code == 200
    assert r.json["rm"]["status"] == "reprovada"
    assert r.json["rm"]["motivo_reprovacao"] == "Há estoque no setor vizinho."
    assert carla.get("/api/rms/fila").json["rms"] == []
    assert "reprovada" in emails(app)[-1]["assunto"]


def test_validacao_de_payload(app):
    ana = cliente(app, "ana")
    r = ana.post("/api/rms", json=payload(itens=[], urgencia="xyz",
                                          data_necessidade=str(date.today() - timedelta(days=1))))
    assert r.status_code == 422
    for trecho in ("pelo menos um item", "Urgência inválida", "passado"):
        assert trecho in r.json["erro"]
    r = ana.post("/api/rms", json=payload(itens=[{"descricao": "X", "quantidade": 0, "unidade": "M"}]))
    assert r.status_code == 422 and "quantidade" in r.json["erro"] and "unidade" in r.json["erro"]


def test_filtros_da_listagem(app):
    ana = cliente(app, "ana")
    a = ana.post("/api/rms", json=payload()).json["rm"]
    b = ana.post("/api/rms", json=payload()).json["rm"]
    cliente(app, "carla").patch(f"/api/rms/{a['id']}/aprovar", json={})

    assert [r["id"] for r in ana.get("/api/rms?status=aprovada").json["rms"]] == [a["id"]]
    assert [r["id"] for r in ana.get("/api/rms?status=pendente").json["rms"]] == [b["id"]]
    assert [r["id"] for r in ana.get(f"/api/rms?numero={b['numero'][-4:]}").json["rms"]] == [b["id"]]
    amanha = str(date.today() + timedelta(days=1))
    assert ana.get(f"/api/rms?de={amanha}").json["rms"] == []
    assert ana.get("/api/rms?status=foo").status_code == 400


# ------------------------------------------------------------------ segurança

def test_token_expirado(app):
    cliente(app, "ana").post("/api/rms", json=payload())
    token = token_do_email(emails(app)[0])
    with app.app_context():
        conn = get_db()
        conn.execute("UPDATE tokens_aprovacao SET expira_em = '2000-01-01T00:00:00Z'")
    r = app.test_client().post(f"/api/token/{token}/aprovar", json={})
    assert r.status_code == 410 and "expirou" in r.json["erro"]


def test_token_ja_utilizado(app):
    cliente(app, "ana").post("/api/rms", json=payload())
    token = token_do_email(emails(app)[0])
    c = app.test_client()
    assert c.post(f"/api/token/{token}/aprovar", json={}).status_code == 200
    r = c.post(f"/api/token/{token}/reprovar", json={"motivo": "mudei de ideia"})
    assert r.status_code == 410


def test_token_invalidado_quando_decidido_pelo_sistema(app):
    rm_id = cliente(app, "ana").post("/api/rms", json=payload()).json["rm"]["id"]
    token = token_do_email(emails(app)[0])
    cliente(app, "carla").patch(f"/api/rms/{rm_id}/aprovar", json={})
    assert app.test_client().get(f"/api/token/{token}").status_code == 410


def test_token_invalido(app):
    assert app.test_client().get("/api/token/nao-existe").status_code == 404


def test_token_armazenado_apenas_como_hash(app):
    cliente(app, "ana").post("/api/rms", json=payload())
    token = token_do_email(emails(app)[0])
    with app.app_context():
        guardado = get_db().execute("SELECT token_hash FROM tokens_aprovacao").fetchone()[0]
    assert guardado != token and len(guardado) == 64


def test_solicitante_nao_aprova(app):
    rm_id = cliente(app, "ana").post("/api/rms", json=payload()).json["rm"]["id"]
    ana = cliente(app, "ana")
    assert ana.patch(f"/api/rms/{rm_id}/aprovar", json={}).status_code == 403
    assert ana.get("/api/rms/fila").status_code == 403


def test_aprovador_de_outro_setor_nao_decide(app):
    rm_id = cliente(app, "ana").post("/api/rms", json=payload()).json["rm"]["id"]
    diego = cliente(app, "diego")  # gere Produção/Administrativo, não Manutenção
    assert diego.get(f"/api/rms/{rm_id}").status_code == 404
    assert diego.patch(f"/api/rms/{rm_id}/aprovar", json={}).status_code == 404
    assert diego.get("/api/rms/fila").json["rms"] == []


def test_visibilidade_por_setor(app):
    rm_id = cliente(app, "ana").post("/api/rms", json=payload()).json["rm"]["id"]
    bruno = cliente(app, "bruno")  # Produção
    assert bruno.get("/api/rms").json["rms"] == []
    assert bruno.get(f"/api/rms/{rm_id}").status_code == 404


def test_almoxarifado_ve_apenas_aprovadas(app):
    ana = cliente(app, "ana")
    a = ana.post("/api/rms", json=payload()).json["rm"]
    ana.post("/api/rms", json=payload())
    cliente(app, "carla").patch(f"/api/rms/{a['id']}/aprovar", json={})
    elisa = cliente(app, "elisa")
    assert [r["id"] for r in elisa.get("/api/rms").json["rms"]] == [a["id"]]
    assert elisa.post("/api/rms", json=payload()).status_code == 403


def test_gestor_nao_aprova_propria_rm(app):
    carla = cliente(app, "carla")
    rm = carla.post("/api/rms", json=payload()).json["rm"]
    assert emails(app) == []  # nenhum link gerado para si mesma
    assert carla.patch(f"/api/rms/{rm['id']}/aprovar", json={}).status_code == 403
    det = carla.get(f"/api/rms/{rm['id']}").json["rm"]
    assert det["historico"][-1]["acao"] == "alerta"


def test_decisao_dupla_retorna_conflito(app):
    rm_id = cliente(app, "ana").post("/api/rms", json=payload()).json["rm"]["id"]
    carla = cliente(app, "carla")
    assert carla.patch(f"/api/rms/{rm_id}/aprovar", json={}).status_code == 200
    assert carla.patch(f"/api/rms/{rm_id}/reprovar", json={"motivo": "teste dupla"}).status_code == 409


def test_falha_de_email_nao_impede_criacao(app, monkeypatch):
    from rm_app import emails as mod

    def quebra(*_a, **_k):
        raise ConnectionRefusedError()

    monkeypatch.setattr(mod, "enviar", quebra)
    r = cliente(app, "ana").post("/api/rms", json=payload())
    assert r.status_code == 201
    assert r.json["rm"]["historico"][-1]["acao"] == "falha_email"
