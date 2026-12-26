# -*- coding: utf-8 -*-
"""Conferência do programa já empacotado:  JustiEditor --autoteste [arquivo de resultado]

Abre a janela, escreve, grava, relê, gera o PDF, consulta o dicionário e a conexão segura. Usa uma pasta de
usuário provisória. Devolve 0 se tudo passou. Roda na montagem de cada versão, no Windows, no Linux e no Mac.
"""
import os
import sys
import tempfile
import time
import traceback
import zipfile
from pathlib import Path


def _com_timbre(branco, destino):
    """Um .docx com um timbre de mentira no cabeçalho, feito a partir do papel em branco."""
    w, r = "http://schemas.openxmlformats.org/wordprocessingml/2006/main", "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with zipfile.ZipFile(branco) as z:
        partes = {n: z.read(n).decode("utf-8") for n in z.namelist()}
    d = partes["word/document.xml"]
    i = d.index(">", d.index("<w:sectPr")) + 1
    partes["word/document.xml"] = d[:i] + '<w:headerReference xmlns:r="%s" w:type="default" r:id="rIdT"/>' % r + d[i:]
    n = "word/_rels/document.xml.rels"
    partes[n] = partes[n].replace("</Relationships>", '<Relationship Id="rIdT" Type="%s/header" Target="header9.xml"/></Relationships>' % r)
    n = "[Content_Types].xml"
    partes[n] = partes[n].replace("</Types>", '<Override PartName="/word/header9.xml" ContentType="application/vnd.'
                                  'openxmlformats-officedocument.wordprocessingml.header+xml"/></Types>')
    partes["word/header9.xml"] = ('<w:hdr xmlns:w="%s"><w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="48"/></w:rPr>'
                                  '<w:t>ESCRITÓRIO DE TESTE</w:t></w:r></w:p></w:hdr>' % w)
    with zipfile.ZipFile(destino, "w") as z:
        for n, x in partes.items():
            z.writestr(n, x)


def _passos(casa):
    import justieditor as J
    import documento as dx
    import papel
    import pdf
    from PySide6.QtCore import QLibraryInfo, QTranslator
    from PySide6.QtGui import QFontDatabase, QImage, QPainter, QTextCursor
    J.ambiente()
    app = J.Programa(sys.argv[:1])
    J.preparar(app)
    j = J.Janela()
    yield "abre peça nova", j.carregar()
    yield "papel em branco", papel.modelo() == papel.BRANCO and not j.doc.timbrado
    c = QTextCursor(j.doc.texto)
    c.insertText("O réu não pagou a dívida, conforme prova a certidão.")
    peca, saida = casa / "Peça de teste.docx", casa / "Peça de teste.pdf"
    j.doc.salvar(peca)
    yield "grava e relê", dx.Documento(peca).texto.toPlainText().startswith("O réu não pagou a dívida")
    pdf.salvar_pdf(j.doc, saida)
    yield "gera PDF", saida.read_bytes()[:5] == b"%PDF-" and saida.stat().st_size > 1500
    _com_timbre(papel.BRANCO, casa / "Timbre.docx")
    papel.escolher(casa / "Timbre.docx")
    novo = dx.Documento()
    folha = QImage(400, 566, QImage.Format.Format_RGB32)
    folha.fill(0xFFFFFFFF)
    p = QPainter(folha)
    p.scale(400 / dx.px(novo.largura), 566 / dx.px(novo.altura))
    pdf.desenhar_fundo(p, novo, 1, 1)
    p.end()
    escuros = sum(folha.pixelColor(x, y).lightness() < 128 for x in range(400) for y in range(110))
    yield "papel timbrado aparece na folha", papel.modelo() != papel.BRANCO and escuros > 40 and not novo.limitacoes
    pdf.salvar_pdf(novo, saida)
    yield "PDF com papel timbrado", saida.read_bytes()[:5] == b"%PDF-"
    yield "ícones", not J.QIcon(str(J.ICONE)).pixmap(32, 32).isNull()
    yield "tradução", QTranslator().load("qtbase_pt_BR", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath))
    yield "fonte livre", "TeX Gyre Bonum" in QFontDatabase.families()
    from spylls.hunspell import Dictionary
    d = Dictionary.from_files(str(dx.PASTA / "dicionario" / "pt_BR"))
    yield "dicionário", d.lookup("petição") and not d.lookup("petissão")
    j.show()
    fim = time.time() + 2
    while time.time() < fim:
        app.processEvents()
    yield "janela na tela", j.isVisible()
    outra = casa / "Outra peça.docx"
    dx.Documento().gravar(outra)
    import threading
    import unico
    canal = unico.atender(app, j.receber)
    pedido = threading.Thread(target=unico._entregar, args=([str(outra)],))
    pedido.start()                                  # como se o usuário abrisse o programa outra vez
    fim = time.time() + 15
    while time.time() < fim and (pedido.is_alive() or len(j.guias) < 2):
        app.processEvents()
    canal.close()
    yield "segunda abertura vira guia", len(j.guias) == 2 and j.doc.caminho == outra
    import autosalvar
    autosalvar.INTERVALO = 1
    QTextCursor(j.doc.texto).insertText("Mudança nova.")
    fim = time.time() + 10
    while time.time() < fim and j.doc.texto.isModified():
        app.processEvents()
    yield "salva sozinho", dx.Documento(outra).texto.toPlainText().startswith("Mudança nova.") and j.doc.original.exists()
    import urllib.error
    import urllib.request
    try:
        urllib.request.urlopen(urllib.request.Request("https://github.com", method="HEAD"), timeout=20)
        certo = True
    except urllib.error.HTTPError:
        certo = True                                # respondeu: o certificado foi aceito
    except urllib.error.URLError as e:
        certo = "CERTIFICATE" not in str(e).upper()  # sem internet não reprova, certificado sim
    yield "conexão segura", certo


def rodar(args):
    linhas, certo = [], True
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as casa:
        os.environ["HOME"] = os.environ["USERPROFILE"] = casa
        try:
            for nome, passou in _passos(Path(casa)):
                certo = certo and bool(passou)
                linhas.append("%s %s" % ("ok   " if passou else "FALHA", nome))
        except Exception:
            certo = False
            linhas.append("FALHA " + traceback.format_exc())
    texto = "\n".join(linhas) + "\n"
    if args:
        Path(args[0]).write_text(texto, encoding="utf-8")
    elif sys.stdout:
        sys.stdout.write(texto)
        sys.stdout.flush()
    return 0 if certo else 1
