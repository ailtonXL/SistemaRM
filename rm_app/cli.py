"""Comandos de administração: flask --app rm_app <comando>."""
from __future__ import annotations

import click

from .auth import PERFIS, hash_senha
from .db import get_db, transacao


def registrar_comandos(app):
    @app.cli.command("criar-setor")
    @click.option("--nome", required=True)
    @click.option("--centro-custo", required=True)
    def criar_setor(nome, centro_custo):
        """Cadastra um setor / centro de custo."""
        with transacao() as c:
            c.execute("INSERT INTO setores (nome, centro_custo) VALUES (?, ?)", (nome, centro_custo))
        click.echo(f"Setor '{nome}' criado.")

    @app.cli.command("criar-usuario")
    @click.option("--nome", required=True)
    @click.option("--email", required=True)
    @click.option("--perfil", type=click.Choice(PERFIS), required=True)
    @click.option("--setor", "setor_nome", required=True, help="Nome do setor do usuário")
    @click.option("--gestor-de", multiple=True, help="Setor(es) que este aprovador gere")
    @click.password_option("--senha")
    def criar_usuario(nome, email, perfil, setor_nome, gestor_de, senha):
        """Cadastra um usuário (e, opcionalmente, o define como gestor de setores)."""
        conn = get_db()
        setor = conn.execute("SELECT id FROM setores WHERE nome = ?", (setor_nome,)).fetchone()
        if setor is None:
            raise click.ClickException(f"Setor '{setor_nome}' não existe.")
        with transacao() as c:
            uid = c.execute(
                "INSERT INTO usuarios (nome, email_corporativo, senha_hash, perfil, setor_id) VALUES (?,?,?,?,?)",
                (nome, email.lower(), hash_senha(senha), perfil, setor["id"]),
            ).lastrowid
            for s in gestor_de:
                if c.execute("UPDATE setores SET gestor_id = ? WHERE nome = ?", (uid, s)).rowcount == 0:
                    raise click.ClickException(f"Setor '{s}' não existe.")
        click.echo(f"Usuário {email} criado (id {uid}).")

    @app.cli.command("seed-demo")
    def seed_demo():
        """Cria setores e usuários de demonstração (senha: Rm@12345)."""
        conn = get_db()
        if conn.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]:
            raise click.ClickException("O banco já tem usuários; seed não executado.")
        dominio = app.config["DOMINIOS_PERMITIDOS"][0]
        senha = hash_senha("Rm@12345")
        with transacao() as c:
            setores = {}
            for nome, cc in [("Manutenção", "CC-1010"), ("Produção", "CC-2020"),
                             ("Administrativo", "CC-3030"), ("Almoxarifado", "CC-4040")]:
                setores[nome] = c.execute(
                    "INSERT INTO setores (nome, centro_custo) VALUES (?, ?)", (nome, cc)).lastrowid
            usuarios = [
                ("Ana Souza", "ana", "solicitante", "Manutenção"),
                ("Bruno Lima", "bruno", "solicitante", "Produção"),
                ("Carla Mendes", "carla", "aprovador", "Manutenção"),
                ("Diego Rocha", "diego", "aprovador", "Administrativo"),
                ("Elisa Prado", "elisa", "almoxarifado", "Almoxarifado"),
            ]
            ids = {}
            for nome, login, perfil, setor in usuarios:
                ids[login] = c.execute(
                    "INSERT INTO usuarios (nome, email_corporativo, senha_hash, perfil, setor_id) VALUES (?,?,?,?,?)",
                    (nome, f"{login}@{dominio}", senha, perfil, setores[setor])).lastrowid
            # Carla gere Manutenção; Diego (diretor) gere Produção, Administrativo e Almoxarifado
            c.execute("UPDATE setores SET gestor_id = ? WHERE nome = 'Manutenção'", (ids["carla"],))
            c.execute("UPDATE setores SET gestor_id = ? WHERE nome IN ('Produção','Administrativo','Almoxarifado')",
                      (ids["diego"],))
        click.echo(f"Dados de demonstração criados. Logins: ana, bruno, carla, diego, elisa @{dominio} — senha Rm@12345")
