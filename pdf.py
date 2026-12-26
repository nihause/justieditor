# -*- coding: utf-8 -*-
"""Geração de PDF.

Documento simples sai direto do editor, igual à tela. Quando o arquivo tem algo que a
tela não mostra com fidelidade (tabela, nota, outro cabeçalho), quem converte é o Word
ou o LibreOffice, para o PDF nunca sair com pedaço faltando.
"""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from PySide6.QtCore import QMarginsF, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import (QAbstractTextDocumentLayout, QColor, QFont, QImage, QPageSize, QPainter,
                           QPalette, QPdfWriter)

import documento as dx
import papel

_fundo = None


def desenhar_fundo(p, doc, pagina, total):
    """Timbrado e número da página, com a origem do pintor no canto da folha."""
    global _fundo
    if not doc.timbrado:
        if doc.timbre is not None:
            doc.timbre.desenhar(p, pagina, total)
        return
    arquivo = papel.imagem()
    if arquivo and (_fundo is None or _fundo[0] != arquivo.stat().st_mtime):
        _fundo = arquivo.stat().st_mtime, QImage(str(arquivo))
    if _fundo:
        p.drawImage(QRectF(0, 0, dx.px(doc.largura), dx.px(doc.altura)), _fundo[1])
    normal = QFont(dx.FONTE)
    normal.setPixelSize(max(1, round(11 * dx.DPI / 72)))
    negrito = QFont(normal)
    negrito.setBold(True)
    partes = [("Página ", normal), (str(pagina), negrito), (" de ", normal), (str(total), negrito)]
    p.setPen(QColor("black"))
    larguras = []
    for t, f in partes:
        p.setFont(f)
        larguras.append(p.fontMetrics().horizontalAdvance(t))
    x = 312 * dx.DPI / 72 - sum(larguras) / 2
    for (t, f), l in zip(partes, larguras):
        p.setFont(f)
        p.drawText(QRectF(x, 793 * dx.DPI / 72, l + 4, 16 * dx.DPI / 72), Qt.AlignmentFlag.AlignLeft, t)
        x += l


def desenhar_marcadores(p, doc, area):
    """Números e marcadores das listas, ao lado da primeira linha de cada parágrafo."""
    lay = doc.texto.documentLayout()
    for n, (rotulo, nivel) in doc.rotulos().items():
        b = doc.texto.findBlockByNumber(n)
        r = lay.blockBoundingRect(b)
        if not rotulo or r.top() > area.bottom() or r.bottom() < area.top():
            continue
        linha = b.layout().lineAt(0)
        if not linha.isValid():
            continue
        # A cara do número segue o começo do texto, como a marca de parágrafo do Word.
        it = b.begin()
        f = it.fragment().charFormat() if not it.atEnd() else b.charFormat()
        fonte = QFont(f.fontFamilies()[0] if f.fontFamilies() else dx.FONTE)
        fonte.setPixelSize(max(1, round((f.fontPointSize() or dx.CORPO) * dx.DPI / 72)))
        fonte.setBold(f.fontWeight() >= 600 if nivel.negrito is None else nivel.negrito)
        fonte.setItalic(f.fontItalic() if nivel.italico is None else nivel.italico)
        fonte.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        p.setFont(fonte)
        cor = QColor("#" + nivel.cor) if nivel.cor and nivel.cor != "auto" else None
        pincel = f.foreground()
        p.setPen(cor or (pincel.color() if pincel.style() != Qt.BrushStyle.NoBrush else QColor("black")))
        larg = p.fontMetrics().horizontalAdvance(rotulo)
        texto = r.x() + linha.x()
        x = texto - float(b.blockFormat().property(dx.listas.P_MARCA) or 0)
        x = min(x - larg if nivel.direita else x, texto - larg - 4)     # número comprido não invade o texto
        p.drawText(QPointF(x, r.y() + linha.y() + linha.ascent()), rotulo)


def _pelo_editor(doc, destino):
    w = QPdfWriter(str(destino))
    w.setCreator("JustiEditor")
    w.setResolution(600)
    w.setPageSize(QPageSize(QSizeF(doc.largura / 20, doc.altura / 20), QPageSize.Unit.Point, "folha",
                            QPageSize.SizeMatchPolicy.ExactMatch))
    w.setPageMargins(QMarginsF(0, 0, 0, 0))
    p = QPainter()
    if not p.begin(w):
        raise dx.ErroDocumento("Não consegui gravar o PDF. Ele está aberto em outro programa?")
    escala = 600 / dx.DPI
    alt = dx.px(doc.altura)
    total = doc.texto.pageCount()
    ctx = QAbstractTextDocumentLayout.PaintContext()
    ctx.palette.setColor(QPalette.ColorRole.Text, QColor("black"))
    for n in range(total):
        if n:
            w.newPage()
        p.save()
        p.scale(escala, escala)
        desenhar_fundo(p, doc, n + 1, total)
        p.translate(0, -n * alt)
        area = QRectF(0, n * alt, dx.px(doc.largura), alt)
        p.setClipRect(area)
        ctx.clip = area
        doc.texto.documentLayout().draw(p, ctx)
        desenhar_marcadores(p, doc, area)
        p.restore()
    p.end()


_PS = """$ErrorActionPreference='Stop'
$w=New-Object -ComObject Word.Application
try { $w.Visible=$false; $w.DisplayAlerts=0
  $d=$w.Documents.Open($env:JE_ENTRADA,$false,$true)
  $d.ExportAsFixedFormat($env:JE_SAIDA,17); $d.Close([ref]0) } finally { $w.Quit([ref]0) }"""


def _pelo_conversor(doc, destino, pasta):
    entrada = Path(pasta) / "documento.docx"
    saida = Path(pasta) / "documento.pdf"
    doc.gravar(entrada)
    tentativas = []
    office = shutil.which("soffice") or shutil.which("libreoffice")
    if os.name == "nt":
        tentativas.append(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS])
        padrao = Path(os.environ.get("ProgramFiles", "")) / "LibreOffice/program/soffice.exe"
        office = office or (str(padrao) if padrao.exists() else None)
    mac = Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")
    office = office or (str(mac) if mac.exists() else None)
    if office:
        tentativas.append([office, "-env:UserInstallation=" + (Path(pasta) / "perfil").as_uri(), "--headless",
                           "--convert-to", "pdf", "--outdir", str(pasta), str(entrada)])
    amb = dict(os.environ, JE_ENTRADA=str(entrada), JE_SAIDA=str(saida))
    for cmd in tentativas:
        try:
            subprocess.run(cmd, env=amb, timeout=180, capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired):
            continue
        if saida.exists() and saida.stat().st_size:
            shutil.copyfile(saida, destino)
            return
    raise dx.ErroDocumento(
        "Este documento tem %s. Para o PDF sair completo é preciso ter o Word ou o LibreOffice "
        "instalado, e não consegui usar nenhum dos dois. O PDF não foi gerado."
        % ", ".join(sorted(doc.limitacoes)))


def salvar_pdf(doc, destino):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta:
        pronto = Path(pasta) / "saida.pdf"
        if doc.limitacoes:
            _pelo_conversor(doc, pronto, pasta)
        else:
            _pelo_editor(doc, pronto)
        shutil.copyfile(pronto, destino)
