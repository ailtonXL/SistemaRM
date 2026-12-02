"""Envio de e-mail transacional.

Com SMTP_HOST configurado, envia pelo servidor SMTP corporativo.
Sem SMTP_HOST (desenvolvimento), grava cada mensagem como arquivo .eml em OUTBOX_DIR.
"""
from __future__ import annotations

import logging
import re
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path

from flask import current_app

log = logging.getLogger(__name__)
LOGO_EMAIL = Path(__file__).parent / "static" / "img" / "oxbow-logo-email.png"


def _texto_puro(html: str) -> str:
    texto = re.sub(r"<(br|/p|/tr|/h\d)\s*/?>", "\n", html, flags=re.I)
    texto = re.sub(r"<[^>]+>", "", texto)
    texto = re.sub(r"[ \t]+", " ", texto)
    return re.sub(r"\n\s*\n+", "\n\n", texto).strip()


def enviar(para: str, assunto: str, html: str, anexos: list[tuple[str, bytes]] | None = None) -> None:
    cfg = current_app.config
    msg = EmailMessage()
    msg["From"] = cfg["SMTP_REMETENTE"]
    msg["To"] = para
    msg["Subject"] = assunto
    msg["Message-ID"] = make_msgid(domain="rm.local")
    msg.set_content(_texto_puro(html))
    msg.add_alternative(html, subtype="html")
    if "cid:logo-oxbow" in html:  # logo embutida (aparece mesmo com imagens externas bloqueadas)
        parte_html = msg.get_payload()[-1]
        parte_html.add_related(LOGO_EMAIL.read_bytes(), maintype="image", subtype="png",
                               cid="<logo-oxbow>", filename="oxbow-brasil.png", disposition="inline")
    for nome, conteudo in anexos or []:
        msg.add_attachment(conteudo, maintype="application", subtype="pdf", filename=nome)

    if not cfg["SMTP_HOST"]:
        pasta = Path(cfg["OUTBOX_DIR"])
        pasta.mkdir(parents=True, exist_ok=True)
        carimbo = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        destino = re.sub(r"[^a-zA-Z0-9]+", "_", para)
        arquivo = pasta / f"{carimbo}_{destino}.eml"
        arquivo.write_bytes(bytes(msg))
        log.info("E-mail gravado na caixa de saída local: %s", arquivo)
        return

    contexto = ssl.create_default_context()
    if cfg["SMTP_SSL"]:
        servidor = smtplib.SMTP_SSL(cfg["SMTP_HOST"], cfg["SMTP_PORT"], context=contexto, timeout=20)
    else:
        servidor = smtplib.SMTP(cfg["SMTP_HOST"], cfg["SMTP_PORT"], timeout=20)
    with servidor:
        if not cfg["SMTP_SSL"] and cfg["SMTP_STARTTLS"]:
            servidor.starttls(context=contexto)
        if cfg["SMTP_USER"]:
            servidor.login(cfg["SMTP_USER"], cfg["SMTP_PASSWORD"])
        servidor.send_message(msg)
    log.info("E-mail enviado para %s: %s", para, assunto)
