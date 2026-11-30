"""Sistema de Requisição de Materiais (RM) — fábrica da aplicação Flask."""
from __future__ import annotations

from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from . import config
from .db import aplicar_migrations, fechar_db

STATIC_DIR = Path(__file__).parent / "static"


def create_app(overrides: dict | None = None) -> Flask:
    app = Flask(__name__, static_folder=None)
    app.config.update(config.carregar())
    app.json.sort_keys = False
    if overrides:
        app.config.update(overrides)

    if app.config["DATABASE"] != ":memory:":
        Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    aplicar_migrations(app.config["DATABASE"])
    app.teardown_appcontext(fechar_db)

    from .auth import bp as auth_bp
    from .rms import bp as rms_bp
    from .tokens import bp as token_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(rms_bp)
    app.register_blueprint(token_bp)

    from .cli import registrar_comandos

    registrar_comandos(app)

    # Proteção CSRF simples: toda escrita na API precisa ser JSON (formulários de
    # outros sites não conseguem enviar application/json sem preflight CORS).
    @app.before_request
    def exigir_json_em_escritas():
        if request.path.startswith("/api/") and request.method in {"POST", "PATCH", "PUT", "DELETE"}:
            if not request.is_json:
                return jsonify(erro="Envie os dados como application/json."), 415

    @app.after_request
    def cabecalhos_seguranca(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        return resp

    # Front-end (SPA)
    @app.get("/")
    @app.get("/rm/analisar/<path:_token>")
    def index(_token=None):
        return send_from_directory(STATIC_DIR, "index.html")

    @app.get("/static/<path:arquivo>")
    def estaticos(arquivo):
        return send_from_directory(STATIC_DIR, arquivo)

    @app.errorhandler(404)
    def nao_encontrado(_e):
        if request.path.startswith("/api/"):
            return jsonify(erro="Recurso não encontrado."), 404
        return send_from_directory(STATIC_DIR, "index.html"), 404

    return app
