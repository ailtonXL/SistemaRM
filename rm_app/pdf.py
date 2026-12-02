"""PDF do formulário em papel da Oxbow (RM / SC), preenchido com os dados de uma RM aprovada.

O layout reproduz a folha impressa: cabeçalho com tipo e data, setor/máquina/equipamento,
Nº OS / Nº PO, aplicação, número do documento, 10 linhas de itens por folha, conferência de
estoque, assinaturas e as listas de setores, máquinas e equipamentos no rodapé.
RMs com mais de 10 itens geram folhas adicionais.
"""
from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import current_app
from reportlab.lib.colors import Color, HexColor, black, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from .db import get_db

LOGO = Path(__file__).parent / "static" / "img" / "oxbow-simbolo.png"
LINHAS_POR_FOLHA = 10
AZUL = HexColor("#233f92")
CINZA = HexColor("#555555")
CINZA_CLARO = HexColor("#8a8a8a")
DESTAQUE = Color(0.137, 0.247, 0.573, alpha=0.12)
TINTA = HexColor("#1a1a8c")  # campos preenchidos em "caneta azul", como no papel
F, FB = "Helvetica", "Helvetica-Bold"


# ---------------------------------------------------------------- utilidades

def _fuso():
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(current_app.config.get("FUSO_HORARIO", "America/Sao_Paulo"))
    except Exception:  # sem base de fusos (ex.: Windows sem tzdata)
        return timezone(timedelta(hours=-3))


def _local(iso: str | None) -> datetime | None:
    if not iso:
        return None
    return datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(_fuso())


def _qtd(valor: float) -> str:
    texto = f"{valor:,.3f}".rstrip("0").rstrip(".")
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def _caber(texto: str, largura: float, fonte: str, tamanho: float, minimo: float = 5.5) -> tuple[str, float]:
    """Reduz a fonte até o texto caber; se nem assim couber, corta com reticências."""
    t = tamanho
    while t > minimo and stringWidth(texto, fonte, t) > largura:
        t -= 0.25
    if stringWidth(texto, fonte, t) <= largura:
        return texto, t
    while texto and stringWidth(texto + "…", fonte, t) > largura:
        texto = texto[:-1]
    return texto.rstrip() + "…", t


class _Folha:
    """Desenha uma folha do formulário. Coordenadas em pontos, origem no canto inferior esquerdo."""

    def __init__(self, c: canvas.Canvas, rm: dict, itens: list[dict], primeiro: int, folha: int, total: int):
        self.c, self.rm, self.itens = c, rm, itens
        self.primeiro, self.folha, self.total = primeiro, folha, total
        self.W, self.H = A4
        self.x0, self.x1 = 26, self.W - 26
        g = 3  # espaço entre as caixas internas
        largura = self.x1 - self.x0 - 2 * g - 4
        self.cols = []
        x = self.x0 + 2
        for frac in (0.356, 0.354, 0.290):
            w = largura * frac
            self.cols.append((x, x + w))
            x += w + g
        self.g = g

    # -- primitivas
    def caixa(self, x0, y0, x1, y1, lw=1.5, raio=0):
        self.c.setLineWidth(lw)
        self.c.setStrokeColor(black)
        if raio:
            self.c.roundRect(x0, y0, x1 - x0, y1 - y0, raio, stroke=1, fill=0)
        else:
            self.c.rect(x0, y0, x1 - x0, y1 - y0, stroke=1, fill=0)

    def texto(self, x, y, s, fonte=F, tam=9, cor=black, centro=False, direita=False):
        self.c.setFont(fonte, tam)
        self.c.setFillColor(cor)
        if centro:
            self.c.drawCentredString(x, y, s)
        elif direita:
            self.c.drawRightString(x, y, s)
        else:
            self.c.drawString(x, y, s)

    def linha(self, x0, y0, x1, y1, lw=0.8, cor=black, tracejado=None):
        self.c.setLineWidth(lw)
        self.c.setStrokeColor(cor)
        self.c.setDash(*(tracejado or ([], 0)))
        self.c.line(x0, y0, x1, y1)
        self.c.setDash([], 0)

    def pontos(self, x0, x1, y, n):
        passo = (x1 - x0) / (n + 1)
        self.c.setFillColor(HexColor("#444444"))
        for i in range(1, n + 1):
            self.c.circle(x0 + passo * i, y, 0.55, stroke=0, fill=1)

    def marcar(self, x, y, lado=9, marcado=False):
        self.caixa(x, y, x + lado, y + lado, lw=1.1, raio=1.5)
        if marcado:
            self.c.setStrokeColor(TINTA)
            self.c.setLineWidth(1.6)
            self.c.line(x + 1.8, y + 1.8, x + lado - 1.8, y + lado - 1.8)
            self.c.line(x + 1.8, y + lado - 1.8, x + lado - 1.8, y + 1.8)

    # -- blocos
    def desenhar(self):
        topo = self.H - 34
        y = topo
        y = self.cabecalho(y)
        y = self.identificacao(y - self.g)
        y = self.tabela(y - self.g)
        y = self.estoque(y - self.g)
        y = self.assinaturas(y - self.g)
        fundo = self.listas(y - self.g)
        self.caixa(self.x0, fundo - 2, self.x1, topo + 2, lw=2.4)
        self.rodape(fundo - 2)

    def cabecalho(self, y):
        h = 48
        (a0, a1), (b0, b1), (c0, c1) = self.cols
        for x0, x1 in self.cols:
            self.caixa(x0, y - h, x1, y, lw=1.6)
        # Logo
        if LOGO.exists():
            img = ImageReader(str(LOGO))
            iw, ih = img.getSize()
            lh = 24
            lw = iw * lh / ih
            lx = (a0 + a1) / 2 - (lw + 4 + stringWidth("Oxbow", F, 19)) / 2
            self.c.drawImage(img, lx, y - h / 2 - lh / 2, lw, lh, mask="auto")
            self.texto(lx + lw + 4, y - h / 2 - 6.5, "Oxbow", F, 19, CINZA)
        # Tipo
        tipo = self.rm.get("tipo") or "rm"
        self.marcar(b0 + 9, y - 19, marcado=tipo == "rm")
        self.texto(b0 + 23, y - 17.5, "RM-REQUISIÇÃO DE MATERIAL", F, 9.2)
        self.marcar(b0 + 9, y - 38, marcado=tipo == "sc")
        self.texto(b0 + 23, y - 36.5, "SC-SOLICITAÇÃO DE COMPRA", F, 9.2)
        # Data
        self.texto((c0 + c1) / 2, y - 16, "Data:", FB, 11, centro=True)
        dt = _local(self.rm.get("criado_em"))
        self.linha(c0 + 30, y - 39, c1 - 30, y - 39, lw=0.9)
        if dt:
            self.texto((c0 + c1) / 2, y - 36.5, dt.strftime("%d/%m/%Y"), FB, 12, TINTA, centro=True)
        return y - h

    def identificacao(self, y):
        h = 84
        (a0, a1), (b0, b1), (c0, c1) = self.cols
        for x0, x1 in self.cols:
            self.caixa(x0, y - h, x1, y, lw=1.6)
        # Setor / Máquinas / Equipamentos com o código na caixinha
        campos = (("SETOR", self.rm.get("local")), ("MÁQUINAS", self.rm.get("maquina")),
                  ("EQUIPAMENTOS", self.rm.get("equipamento")))
        bx0, bx1 = a1 - 46, a1 - 10
        for i, (rot, valor) in enumerate(campos):
            cy = y - 17 - i * 25
            self.texto((a0 + bx0) / 2, cy - 4, rot, F, 9.5, centro=True)
            self.caixa(bx0, cy - 9, bx1, cy + 9, lw=1.3, raio=3)
            if valor:
                self.texto((bx0 + bx1) / 2, cy - 4.5, valor["codigo"], FB, 12, TINTA, centro=True)
        # Nº OS / Nº PO / Aplicação
        meio = (b0 + b1) / 2
        self.texto(b0 + 9, y - 22, "Nº OS:", F, 9.2)
        self.linha(b0 + 38, y - 23, meio - 6, y - 23)
        self.texto(meio - 2, y - 22, "/", F, 10)
        self.texto(meio + 6, y - 22, "Nº PO:", F, 9.2)
        self.linha(meio + 36, y - 23, b1 - 8, y - 23)
        for valor, x_ini, x_fim in ((self.rm.get("numero_os"), b0 + 40, meio - 8),
                                    (self.rm.get("numero_po"), meio + 38, b1 - 10)):
            if valor:
                s, t = _caber(valor, x_fim - x_ini, FB, 9.5)
                self.texto(x_ini, y - 21, s, FB, t, TINTA)
        self.texto(meio, y - 44, "Aplicação / PATRIMÔNIO", F, 9.2, centro=True)
        self.linha(b0 + 10, y - 70, b1 - 10, y - 70, lw=1.1)
        if self.rm.get("aplicacao"):
            s, t = _caber(self.rm["aplicacao"], b1 - b0 - 22, FB, 9.5)
            self.texto(meio, y - 67, s, FB, t, TINTA, centro=True)
        # Documento Nº
        self.texto((c0 + c1) / 2, y - 16, "Documento", FB, 9.8, CINZA, centro=True)
        numero = self.rm["numero"]
        rotulo_w = stringWidth("Nº: ", FB, 13)
        s, t = _caber(numero, c1 - c0 - 16 - rotulo_w, FB, 15, minimo=11)
        if s == numero:  # cabe na mesma linha, como no papel
            xi = (c0 + c1) / 2 - (rotulo_w + stringWidth(s, FB, t)) / 2
            self.texto(xi, y - 50, "Nº:", FB, 13)
            self.texto(xi + rotulo_w, y - 50, s, FB, t, TINTA)
        else:  # número longo: rótulo em cima, número embaixo
            self.texto((c0 + c1) / 2, y - 40, "Nº:", FB, 12, centro=True)
            s, t = _caber(numero, c1 - c0 - 12, FB, 13, minimo=7)
            self.texto((c0 + c1) / 2, y - 57, s, FB, t, TINTA, centro=True)
        if self.total > 1:
            self.texto((c0 + c1) / 2, y - 72, f"Folha {self.folha} de {self.total}", F, 8, CINZA, centro=True)
        return y - h

    def tabela(self, y):
        hc, hl = 32, 23.5
        h = hc + hl * LINHAS_POR_FOLHA
        (a0, a1), (b0, b1), (c0, c1) = self.cols
        cm = (c0 + c1) / 2
        # Cabeçalhos
        self.caixa(a0, y - hc, a1, y, lw=1.6)
        self.texto((a0 + a1) / 2, y - 19, "CÓD. MATERIAL", FB, 9.5, centro=True)
        self.caixa(b0, y - hc, b1, y, lw=1.6)
        self.texto((b0 + b1) / 2, y - 19, "DESCRIÇÃO", FB, 9.5, centro=True)
        self.caixa(c0, y - hc, c1, y, lw=1.6)
        self.texto(cm, y - 11, "Quantidade", FB, 9.2, CINZA, centro=True)
        self.linha(c0, y - 15, c1, y - 15, lw=1.3)
        self.linha(cm, y - hc, cm, y - 15, lw=1.3)
        self.texto((c0 + cm) / 2, y - 26, "Solicitada", FB, 8.8, CINZA, centro=True)
        self.texto((cm + c1) / 2, y - 26, "Entregue", FB, 8.8, CINZA, centro=True)
        # Corpo
        topo = y - hc
        fundo = topo - hl * LINHAS_POR_FOLHA
        self.caixa(a0, fundo, a1, topo, lw=1.6)
        self.caixa(b0, fundo, b1, topo, lw=1.6)
        self.caixa(c0, fundo, cm - 1.5, topo, lw=1.6)
        self.caixa(cm + 1.5, fundo, c1, topo, lw=1.6)
        num_w = 17
        self.linha(a0 + num_w, fundo, a0 + num_w, topo, lw=1.2)
        slots0, slots1 = a0 + num_w + 6, a1 - 6
        passo = (slots1 - slots0) / 10
        for i in range(LINHAS_POR_FOLHA):
            yt = topo - i * hl
            yb = yt - hl
            if i:
                for x0, x1 in ((a0, a1), (b0, b1), (c0, cm - 1.5), (cm + 1.5, c1)):
                    self.linha(x0, yt, x1, yt, lw=0.9)
            n = self.primeiro + i
            self.texto(a0 + 2.5, yb + 8, f"{n}-", F, 8.5)
            item = self.itens[i] if i < len(self.itens) else None
            if item:
                codigo = (item.get("codigo") or "")[:10]
                for k, dig in enumerate(codigo):
                    self.texto(slots0 + passo * (k + 0.5), yb + 7.8, dig, FB, 10, TINTA, centro=True)
                for k in range(len(codigo), 10):
                    self.pontos(slots0 + passo * k, slots0 + passo * (k + 1), yb + 6, 1)
                self.descricao(item["descricao"], b0 + 5, b1 - b0 - 10, yb, hl)
                qtd = f"{_qtd(item['quantidade'])} {item['unidade']}"
                s, t = _caber(qtd, cm - c0 - 8, FB, 9)
                self.texto((c0 + cm) / 2, yb + 8, s, FB, t, TINTA, centro=True)
            else:
                self.pontos(slots0, slots1, yb + 6, 10)
                self.pontos(c0 + 4, cm - 4, yb + 6, 3)
            self.pontos(cm + 4, c1 - 4, yb + 6, 3)
        return fundo

    def descricao(self, texto, x, largura, yb, hl):
        """Uma linha quando cabe; senão até duas linhas menores, cortando o excedente."""
        s, t = _caber(texto, largura, FB, 9, minimo=8)
        if s == texto:
            self.texto(x, yb + 8, s, FB, t, TINTA)
            return
        t = 7.4
        linhas = simpleSplit(texto, FB, t, largura)
        if len(linhas) > 2:
            resto, _ = _caber(" ".join(linhas[1:]), largura, FB, t, minimo=t)
            linhas = [linhas[0], resto]
        self.texto(x, yb + hl / 2 + 1.6, linhas[0], FB, t, TINTA)
        self.texto(x, yb + hl / 2 - 6.6, linhas[1], FB, t, TINTA)

    def estoque(self, y):
        h = 52
        self.caixa(self.x0 + 2, y - h, self.x1 - 2, y, lw=1.6)
        base = y - h / 2 - 3.5
        x = self.x0 + 42
        self.texto(x, base, "O(s) item(s)", F, 9.5)
        x += stringWidth("O(s) item(s) ", F, 9.5)
        for k in range(6):
            self.linha(x, base - 1.5, x + 22, base - 1.5, lw=0.9)
            x += 22
            if k < 5:
                self.texto(x + 0.5, base, "-", F, 9.5)
                x += 4.5
        x += 4
        frase = "têm as quantidades em Estoque?  Sim (    )  /  Não (    )"
        self.texto(x, base, frase, F, 9.5)
        return y - h

    def assinaturas(self, y):
        h = 36
        meio = self.x0 + (self.x1 - self.x0) * 0.5
        aprov = _local(self.rm.get("decidido_em"))
        dados = (
            (("Solicitado Por:", self.rm.get("solicitante")), ("Entregue Por:", None)),
            (("Autorizado Por:", (f"{self.rm.get('aprovador')}  —  {aprov:%d/%m/%Y %H:%M}"
                                  if self.rm.get("aprovador") and aprov else self.rm.get("aprovador"))),
             ("Recebido Por:", None)),
        )
        for linha_i, pares in enumerate(dados):
            yt = y - linha_i * (h + self.g)
            self.caixa(self.x0 + 2, yt - h, self.x1 - 2, yt, lw=1.6)
            for (rotulo, valor), x in zip(pares, (self.x0 + 6, meio)):
                self.texto(x, yt - 12, rotulo, FB, 9.5)
                if valor:
                    s, t = _caber(valor, meio - x - 12, FB, 9.5)
                    self.texto(x + 4, yt - 28, s, FB, t, TINTA)
        return y - 2 * h - self.g

    def listas(self, y):
        h = 206
        (a0, a1), (b0, b1), (c0, c1) = self.cols
        conn = get_db()
        blocos = (
            ("SETORES", "locais", self.rm.get("local"), a0, a1),
            ("MÁQUINAS / VEÍCULOS", "maquinas", self.rm.get("maquina"), b0, b1),
            ("EQUIPAMENTOS", "equipamentos", self.rm.get("equipamento"), c0, c1),
        )
        for titulo, tabela, escolhido, x0, x1 in blocos:
            self.caixa(x0, y - h, x1, y, lw=1.6)
            self.texto((x0 + x1) / 2, y - 13, titulo, FB, 9.5, centro=True)
            self.linha(x0, y - 18, x1, y - 18, lw=1.3)
            linhas = conn.execute(f"SELECT id, codigo, nome FROM {tabela} ORDER BY codigo").fetchall()
            for i, r in enumerate(linhas):
                ly = y - 28 - i * 8.6
                sel = escolhido and escolhido["id"] == r["id"]
                if sel:
                    self.c.setFillColor(DESTAQUE)
                    self.c.rect(x0 + 2, ly - 2.4, x1 - x0 - 4, 8.4, stroke=0, fill=1)
                fonte, cor = (FB, TINTA) if sel else (F, CINZA)
                self.texto(x0 + 5, ly, r["codigo"], fonte, 6.6, cor)
                self.texto(x0 + (30 if tabela == "locais" else 17), ly, r["nome"].upper(), fonte, 6.6, cor)
        return y - h

    def rodape(self, y):
        partes = [f"Documento {self.rm['numero']}"]
        if self.rm.get("data_necessidade"):
            d = self.rm["data_necessidade"]
            partes.append(f"Necessário até {d[8:10]}/{d[5:7]}/{d[0:4]}")
        urg = {"normal": "Normal", "alta": "Alta", "critica": "Crítica"}.get(self.rm.get("urgencia"))
        if urg:
            partes.append(f"Urgência {urg}")
        partes.append(f"Setor solicitante: {self.rm.get('setor')} ({self.rm.get('centro_custo')})")
        texto, t = _caber("  ·  ".join(partes), self.x1 - self.x0, F, 7.5)
        self.texto(self.x0, y - 12, texto, F, t, CINZA)
        if self.rm.get("observacao"):
            obs, t = _caber("Observação: " + self.rm["observacao"], self.x1 - self.x0, F, 7.5)
            self.texto(self.x0, y - 22, obs, F, t, CINZA)
        gerado = datetime.now(_fuso()).strftime("%d/%m/%Y %H:%M")
        self.texto(self.x0, 18, f"Gerado pelo Sistema de RM · Oxbow Brasil · {gerado}", F, 6.8, CINZA_CLARO)
        self.texto(self.x1, 18, f"Folha {self.folha}/{self.total}", F, 6.8, CINZA_CLARO, direita=True)


def gerar_pdf_rm(rm: dict) -> bytes:
    """Gera o formulário preenchido. `rm` é o dicionário completo de servicos.carregar_rm."""
    itens = rm.get("itens") or []
    folhas = [itens[i:i + LINHAS_POR_FOLHA] for i in range(0, len(itens), LINHAS_POR_FOLHA)] or [[]]
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"{rm['numero']} — Requisição de Material — Oxbow Brasil")
    c.setAuthor("Sistema de RM · Oxbow Brasil")
    c.setSubject(f"{'Solicitação de Compra' if rm.get('tipo') == 'sc' else 'Requisição de Material'} {rm['numero']}")
    for n, lote in enumerate(folhas, start=1):
        _Folha(c, rm, lote, (n - 1) * LINHAS_POR_FOLHA + 1, n, len(folhas)).desenhar()
        c.showPage()
    c.save()
    return buf.getvalue()


def nome_arquivo(rm: dict) -> str:
    seguro = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in rm["numero"])
    return f"{seguro}.pdf"
