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
from pathlib import Path


def _passos(casa):
    import justieditor as J
    import documento as dx
    import papel
    import pdf
    from PySide6.QtCore import QLibraryInfo, QTranslator
    from PySide6.QtGui import QFontDatabase, QTextCursor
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
