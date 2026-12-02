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
            {"codigo": "1014", "descricao": "Luva nitrílica", "quantidade": 10, "unidade": "CX", "finalidade": "EPI"},
            {"codigo": "110", "descricao": "Graxa", "quantidade": "2,5", "unidade": "KG"},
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
    assert "negada" in emails(app)[-1]["assunto"]


def test_validacao_de_payload(app):
    ana = cliente(app, "ana")
    r = ana.post("/api/rms", json=payload(itens=[], urgencia="xyz",
                                          data_necessidade=str(date.today() - timedelta(days=1))))
    assert r.status_code == 422
    for trecho in ("pelo menos um item", "Urgência inválida", "passado"):
        assert trecho in r.json["erro"]
    r = ana.post("/api/rms", json=payload(itens=[{"codigo": "1", "descricao": "X", "quantidade": 0, "unidade": "M"}]))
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


def test_qualquer_aprovador_decide(app):
    rm_id = cliente(app, "ana").post("/api/rms", json=payload()).json["rm"]["id"]
    diego = cliente(app, "diego")  # Aprovador de outro setor
    assert [r["id"] for r in diego.get("/api/rms/fila").json["rms"]] == [rm_id]
    assert diego.get(f"/api/rms/{rm_id}").json["rm"]["pode_decidir"] is True
    r = diego.patch(f"/api/rms/{rm_id}/aprovar", json={})
    assert r.status_code == 200 and r.json["rm"]["aprovador"] == "Diego Rocha"


def test_somente_cargo_aprovador_decide(app):
    rm_id = cliente(app, "ana").post("/api/rms", json=payload()).json["rm"]["id"]
    for login in ("bruno", "elisa"):  # Solicitante e Almoxarifado
        c = cliente(app, login)
        assert c.patch(f"/api/rms/{rm_id}/aprovar", json={}).status_code == 403
        assert c.get("/api/rms/fila").status_code == 403


def test_token_perde_validade_se_usuario_deixa_de_ser_aprovador(app):
    cliente(app, "ana").post("/api/rms", json=payload())
    token = token_do_email(emails(app)[0])
    with app.app_context():
        get_db().execute("UPDATE usuarios SET perfil = 'solicitante' WHERE nome = 'Carla Mendes'")
    r = app.test_client().post(f"/api/token/{token}/aprovar", json={})
    assert r.status_code == 403 and "Aprovador" in r.json["erro"]


def test_codigo_do_item_obrigatorio(app):
    r = cliente(app, "ana").post("/api/rms", json=payload(itens=[{"descricao": "Luva", "quantidade": 1, "unidade": "UN"}]))
    assert r.status_code == 422 and "código do item" in r.json["erro"]


@pytest.mark.parametrize("codigo", ["EPI-01", "12a", "12345678901", " ", "１２３"])
def test_codigo_somente_numeros_ate_10_digitos(app, codigo):
    item = {"codigo": codigo, "descricao": "Luva", "quantidade": 1, "unidade": "UN"}
    r = cliente(app, "ana").post("/api/rms", json=payload(itens=[item]))
    assert r.status_code == 422 and "código" in r.json["erro"]


def test_codigo_com_10_digitos_aceito(app):
    item = {"codigo": "0123456789", "descricao": "Luva", "quantidade": 1, "unidade": "UN"}
    r = cliente(app, "ana").post("/api/rms", json=payload(itens=[item]))
    assert r.status_code == 201 and r.json["rm"]["itens"][0]["codigo"] == "0123456789"


def test_email_vai_a_todos_aprovadores_quando_setor_sem_gestor(app):
    with app.app_context():
        get_db().execute("UPDATE setores SET gestor_id = NULL WHERE nome = 'Manutenção'")
    cliente(app, "ana").post("/api/rms", json=payload())
    assert sorted(m["para"] for m in emails(app)) == ["carla@empresa.com.br", "diego@empresa.com.br"]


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


def test_aprovador_nao_aprova_propria_rm(app):
    carla = cliente(app, "carla")
    rm = carla.post("/api/rms", json=payload()).json["rm"]
    # O e-mail vai para os outros Aprovadores, nunca para quem pediu
    assert [m["para"] for m in emails(app)] == ["diego@empresa.com.br"]
    assert carla.patch(f"/api/rms/{rm['id']}/aprovar", json={}).status_code == 403
    assert carla.get("/api/rms/fila").json["rms"] == []
    assert cliente(app, "diego").patch(f"/api/rms/{rm['id']}/aprovar", json={}).status_code == 200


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


# ------------------------------------------------------------------ número da RM

def test_numero_informado_na_criacao(app):
    ana = cliente(app, "ana")
    r = ana.post("/api/rms", json=payload(numero=" rm-manut/042 "))
    assert r.status_code == 201 and r.json["rm"]["numero"] == "RM-MANUT/042"
    assert "manualmente" in r.json["rm"]["historico"][0]["detalhe"]
    assert "RM-MANUT/042" in emails(app)[0]["assunto"]


def test_numero_duplicado_na_criacao(app):
    ana = cliente(app, "ana")
    ana.post("/api/rms", json=payload(numero="RM-500"))
    r = ana.post("/api/rms", json=payload(numero="rm-500"))
    assert r.status_code == 409 and "já está em uso" in r.json["erro"]


@pytest.mark.parametrize("numero", ["-RM1", "RM 1 #", "A" * 31, "RM_1", "RM-1-"])
def test_numero_invalido(app, numero):
    r = cliente(app, "ana").post("/api/rms", json=payload(numero=numero))
    assert r.status_code == 422 and "Número da RM inválido" in r.json["erro"]


def test_automatico_pula_numero_ja_usado_manualmente(app):
    ana = cliente(app, "ana")
    ano = date.today().year
    sugerido = ana.get("/api/rms/proximo-numero").json["numero"]
    assert sugerido == f"RM-{ano}-0001"
    assert ana.get("/api/rms/proximo-numero").json["numero"] == sugerido  # consultar não reserva
    ana.post("/api/rms", json=payload(numero=f"RM-{ano}-0001"))
    ana.post("/api/rms", json=payload(numero=f"RM-{ano}-0002"))
    assert ana.post("/api/rms", json=payload()).json["rm"]["numero"] == f"RM-{ano}-0003"


def test_solicitante_altera_numero_da_propria_rm_pendente(app):
    ana = cliente(app, "ana")
    rm = ana.post("/api/rms", json=payload()).json["rm"]
    assert ana.get(f"/api/rms/{rm['id']}").json["rm"]["pode_alterar_numero"] is True
    r = ana.patch(f"/api/rms/{rm['id']}/numero", json={"numero": "os-7781"})
    assert r.status_code == 200 and r.json["rm"]["numero"] == "OS-7781"
    h = r.json["rm"]["historico"][-1]
    assert h["acao"] == "numero_alterado" and h["detalhe"] == f"de {rm['numero']} para OS-7781"
    assert ana.get("/api/rms?numero=7781").json["rms"][0]["id"] == rm["id"]


def test_solicitante_nao_altera_numero_apos_decisao(app):
    ana = cliente(app, "ana")
    rm = ana.post("/api/rms", json=payload()).json["rm"]
    cliente(app, "carla").patch(f"/api/rms/{rm['id']}/aprovar", json={})
    assert ana.get(f"/api/rms/{rm['id']}").json["rm"]["pode_alterar_numero"] is False
    assert ana.patch(f"/api/rms/{rm['id']}/numero", json={"numero": "X1"}).status_code == 403


def test_aprovador_altera_numero_de_qualquer_rm(app):
    rm = cliente(app, "ana").post("/api/rms", json=payload()).json["rm"]
    diego = cliente(app, "diego")
    diego.patch(f"/api/rms/{rm['id']}/aprovar", json={})
    r = diego.patch(f"/api/rms/{rm['id']}/numero", json={"numero": "RM-AJUSTE-1"})
    assert r.status_code == 200 and r.json["rm"]["status"] == "aprovada"


def test_outros_nao_alteram_numero(app):
    rm = cliente(app, "ana").post("/api/rms", json=payload()).json["rm"]
    assert cliente(app, "bruno").patch(f"/api/rms/{rm['id']}/numero", json={"numero": "X1"}).status_code == 404
    assert cliente(app, "elisa").patch(f"/api/rms/{rm['id']}/numero", json={"numero": "X1"}).status_code == 403


def test_alterar_para_numero_em_uso_ou_igual(app):
    ana = cliente(app, "ana")
    a = ana.post("/api/rms", json=payload()).json["rm"]
    b = ana.post("/api/rms", json=payload()).json["rm"]
    assert ana.patch(f"/api/rms/{b['id']}/numero", json={"numero": a["numero"]}).status_code == 409
    assert ana.patch(f"/api/rms/{b['id']}/numero", json={"numero": b["numero"]}).status_code == 422
    assert ana.patch(f"/api/rms/{b['id']}/numero", json={"numero": ""}).status_code == 422


def test_link_do_email_continua_valendo_apos_renumerar(app):
    ana = cliente(app, "ana")
    rm = ana.post("/api/rms", json=payload()).json["rm"]
    token = token_do_email(emails(app)[0])
    ana.patch(f"/api/rms/{rm['id']}/numero", json={"numero": "RM-NOVO-1"})
    c = app.test_client()
    assert c.get(f"/api/token/{token}").json["rm"]["numero"] == "RM-NOVO-1"
    assert c.post(f"/api/token/{token}/aprovar", json={}).status_code == 200


# ------------------------------------------------------------------ formulário em papel / PDF

def _ids(app):
    with app.app_context():
        c = get_db()
        return {t: c.execute(f"SELECT id FROM {t} WHERE codigo = ?", (cod,)).fetchone()[0]
                for t, cod in (("locais", "14"), ("maquinas", "02"), ("equipamentos", "01"))}


def test_catalogos_do_formulario(app):
    cat = cliente(app, "ana").get("/api/catalogos").json
    assert len(cat["locais"]) == 20 and cat["locais"][19]["nome"] == "Galpão"
    assert len(cat["maquinas"]) == 11 and cat["maquinas"][0]["nome"] == "Volvo 220 Implemento Pipa"
    assert len(cat["equipamentos"]) == 11 and cat["equipamentos"][10]["nome"] == "Grabs"


def test_campos_do_formulario_salvos(app):
    ids = _ids(app)
    rm = cliente(app, "ana").post("/api/rms", json=payload(
        tipo="sc", numero_os=" 4471 ", numero_po="PO-0932", aplicacao="Gerador da ETE",
        local_id=ids["locais"], maquina_id=ids["maquinas"], equipamento_id=ids["equipamentos"])).json["rm"]
    assert rm["tipo"] == "sc" and rm["numero_os"] == "4471" and rm["numero_po"] == "PO-0932"
    assert rm["local"]["nome"] == "ETE" and rm["maquina"]["codigo"] == "02" and rm["equipamento"]["codigo"] == "01"


def test_campos_do_formulario_invalidos(app):
    r = cliente(app, "ana").post("/api/rms", json=payload(tipo="xx", local_id=999, numero_os="1" * 21))
    assert r.status_code == 422
    for trecho in ("Tipo inválido", "Setor (local) inválido", "Nº OS"):
        assert trecho in r.json["erro"]


def test_pdf_so_depois_de_aprovada(app):
    ana = cliente(app, "ana")
    rm = ana.post("/api/rms", json=payload()).json["rm"]
    r = ana.get(f"/api/rms/{rm['id']}/pdf")
    assert r.status_code == 409 and "aprovada" in r.json["erro"]
    cliente(app, "carla").patch(f"/api/rms/{rm['id']}/reprovar", json={"motivo": "Sem orçamento este mês."})
    assert ana.get(f"/api/rms/{rm['id']}/pdf").status_code == 409


def test_pdf_da_rm_aprovada(app):
    import io
    from pypdf import PdfReader

    ids = _ids(app)
    ana = cliente(app, "ana")
    rm = ana.post("/api/rms", json=payload(numero="RM-7781", numero_os="4471", aplicacao="Gerador da ETE",
                                           local_id=ids["locais"])).json["rm"]
    cliente(app, "carla").patch(f"/api/rms/{rm['id']}/aprovar", json={})
    r = ana.get(f"/api/rms/{rm['id']}/pdf")
    assert r.status_code == 200 and r.mimetype == "application/pdf"
    assert 'attachment; filename="RM-7781.pdf"' == r.headers["Content-Disposition"]
    texto = PdfReader(io.BytesIO(r.data)).pages[0].extract_text()
    for trecho in ("RM-7781", "Luva nitrílica", "Graxa", "4471", "Gerador da ETE", "Ana Souza", "Carla Mendes",
                   "RM-REQUISIÇÃO DE MATERIAL", "CÓD. MATERIAL", "BLOCO ADMINISTRATIVO", "GRABS"):
        assert trecho in texto, trecho
    assert "inline" in ana.get(f"/api/rms/{rm['id']}/pdf?ver=1").headers["Content-Disposition"]


def test_pdf_com_mais_de_10_itens_gera_duas_folhas(app):
    import io
    from pypdf import PdfReader

    itens = [{"codigo": str(i + 1), "descricao": f"Item {i + 1}", "quantidade": 1, "unidade": "UN"} for i in range(13)]
    ana = cliente(app, "ana")
    rm = ana.post("/api/rms", json=payload(itens=itens)).json["rm"]
    cliente(app, "carla").patch(f"/api/rms/{rm['id']}/aprovar", json={})
    pdf = PdfReader(io.BytesIO(ana.get(f"/api/rms/{rm['id']}/pdf").data))
    assert len(pdf.pages) == 2
    assert "Item 13" in pdf.pages[1].extract_text() and "Folha 2 de 2" in pdf.pages[1].extract_text()


def test_pdf_nao_visivel_para_outro_setor(app):
    rm = cliente(app, "ana").post("/api/rms", json=payload()).json["rm"]
    cliente(app, "carla").patch(f"/api/rms/{rm['id']}/aprovar", json={})
    assert cliente(app, "bruno").get(f"/api/rms/{rm['id']}/pdf").status_code == 404
    assert cliente(app, "elisa").get(f"/api/rms/{rm['id']}/pdf").status_code == 200  # almoxarifado vê aprovadas


def test_email_de_aprovacao_leva_pdf_anexo(app):
    rm = cliente(app, "ana").post("/api/rms", json=payload()).json["rm"]
    cliente(app, "carla").patch(f"/api/rms/{rm['id']}/aprovar", json={})
    ultimo = sorted(Path(app.config["OUTBOX_DIR"]).glob("*.eml"))[-1]
    msg = email.message_from_bytes(ultimo.read_bytes())
    anexos = [p.get_filename() for p in msg.walk() if p.get_content_disposition() == "attachment"]
    assert anexos == [f"{rm['numero']}.pdf"]


def test_email_de_negativa_sem_anexo(app):
    rm = cliente(app, "ana").post("/api/rms", json=payload()).json["rm"]
    cliente(app, "carla").patch(f"/api/rms/{rm['id']}/reprovar", json={"motivo": "Sem orçamento este mês."})
    ultimo = sorted(Path(app.config["OUTBOX_DIR"]).glob("*.eml"))[-1]
    msg = email.message_from_bytes(ultimo.read_bytes())
    assert not [p for p in msg.walk() if p.get_content_disposition() == "attachment"]
    assert "negada" in str(email.header.make_header(email.header.decode_header(msg["Subject"])))
