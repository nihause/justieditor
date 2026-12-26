# -*- coding: utf-8 -*-
"""Papel timbrado. O programa vem com papel em branco; o timbrado de cada escritório fica só no
computador dele, em .justieditor/timbrado:

  MODELO.DOCX    cabeçalho e rodapé que vão para a peça
  timbrado.png   desenho pronto da folha (opcional, das primeiras versões). Sem ele quem desenha é o timbre.py.
"""
import io
import os
import posixpath
import re
import zipfile
from pathlib import Path

from lxml import etree

BRANCO = Path(__file__).resolve().parent / "modelo" / "branco.docx"
PASTA = Path.home() / ".justieditor" / "timbrado"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
FICAM = ("styles", "numbering", "settings", "fontTable", "theme", "header", "footer")
CORE = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<cp:coreProperties '
        'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        '<dcterms:created xsi:type="dcterms:W3CDTF">2026-01-01T00:00:00Z</dcterms:created>'
        '<dcterms:modified xsi:type="dcterms:W3CDTF">2026-01-01T00:00:00Z</dcterms:modified></cp:coreProperties>')


class ErroPapel(Exception):
    pass


def modelo():
    x = PASTA / "MODELO.DOCX"
    return x if x.is_file() else BRANCO


def imagem():
    """Desenho da folha, ou None. Só vale junto do modelo do usuário."""
    x = PASTA / "timbrado.png"
    return x if x.is_file() and modelo() != BRANCO else None


def so_papel(origem, com_cabecalho=True):
    """Bytes de um .docx só com a página, os estilos e (se pedido) cabeçalho e rodapé.

    O texto da peça usada como base, suas imagens, notas e o nome de quem a fez ficam de fora.
    """
    try:
        with zipfile.ZipFile(origem) as z:
            partes = {n: z.read(n) for n in z.namelist()}
        doc = etree.fromstring(partes["word/document.xml"], etree.XMLParser(resolve_entities=False))
        rels = etree.fromstring(partes["word/_rels/document.xml.rels"])
        tipos = etree.fromstring(partes["[Content_Types].xml"])
    except (OSError, KeyError, zipfile.BadZipFile, etree.XMLSyntaxError):
        raise ErroPapel("Este arquivo não é um .docx válido.")
    corpo = doc.find(W + "body")
    sect = corpo.find(W + "sectPr") if corpo is not None else None
    if sect is None:
        raise ErroPapel("Este arquivo não traz a configuração da página.")
    # No Word a última seção herda da anterior o cabeçalho que ela mesma não traz.
    tem, herdadas = {(x.tag, x.get(W + "type")) for x in sect}, {}
    for s in corpo.iter(W + "sectPr"):
        if s is not sect:
            herdadas.update({(x.tag, x.get(W + "type")): x for x in s
                             if x.tag in (W + "headerReference", W + "footerReference")})
    for k, (chave, x) in enumerate(herdadas.items()):
        if chave not in tem:
            sect.insert(k, x)
    figura = any(True for _ in corpo.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}blip",
                                          "{urn:schemas-microsoft-com:vml}imagedata"))
    for el in list(corpo):
        if el is not sect:
            corpo.remove(el)
    etree.SubElement(corpo, W + "p")
    corpo.append(sect)
    refs = [x for x in sect if x.tag in (W + "headerReference", W + "footerReference")]
    if not com_cabecalho:
        for x in refs:
            sect.remove(x)
        refs = []
    elif not refs:
        raise ErroPapel("O papel timbrado não foi trocado.\n\n" + (
            "O timbre deste arquivo está no meio do texto, e não no cabeçalho. No Word, recorte o timbre, clique duas "
            "vezes no alto da folha, cole ali, salve e escolha o arquivo de novo." if figura else
            "Este arquivo não tem cabeçalho nem rodapé. Escolha um .docx com o timbre no cabeçalho."))
    usados = {x.get(R + "id") for x in refs}
    for r in list(rels):
        tipo = r.get("Type", "").rsplit("/", 1)[-1]
        if tipo not in FICAM or (tipo in ("header", "footer") and r.get("Id") not in usados):
            rels.remove(r)
    if "word/settings.xml" in partes:               # as notas saíram, então a configuração delas também
        partes["word/settings.xml"] = re.sub(rb"<w:(footnotePr|endnotePr|attachedTemplate|rsids)\b(?:[^>]*/>|.*?</w:\1>)", b"",
                                             partes["word/settings.xml"], flags=re.S)
    partes.pop("word/_rels/settings.xml.rels", None)
    xml = lambda el: etree.tostring(el, xml_declaration=True, encoding="UTF-8", standalone=True)
    partes["word/document.xml"], partes["word/_rels/document.xml.rels"] = xml(doc), xml(rels)
    ficam, fila = {"word/document.xml"}, ["word/document.xml"]
    while fila:                                     # só o que ainda é usado, a partir do documento
        n = fila.pop()
        rel = posixpath.join(posixpath.dirname(n), "_rels", posixpath.basename(n) + ".rels")
        if rel not in partes:
            continue
        ficam.add(rel)
        for r in etree.fromstring(partes[rel]):
            if r.get("TargetMode") == "External":
                continue
            alvo = r.get("Target", "")
            alvo = alvo[1:] if alvo.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(n), alvo))
            if alvo in partes and alvo not in ficam:
                ficam.add(alvo)
                fila.append(alvo)
    for x in list(tipos):
        if x.get("PartName") and x.get("PartName")[1:] not in ficam | {"docProps/core.xml"}:
            tipos.remove(x)
    ct = "{http://schemas.openxmlformats.org/package/2006/content-types}Override"
    if not any(x.get("PartName") == "/docProps/core.xml" for x in tipos):
        etree.SubElement(tipos, ct, PartName="/docProps/core.xml",
                         ContentType="application/vnd.openxmlformats-package.core-properties+xml")
    pre = "http://schemas.openxmlformats.org/"
    raiz = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="%spackage/2006/relationships">'
            '<Relationship Id="rId1" Type="%sofficeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '<Relationship Id="rId2" Type="%spackage/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
            '</Relationships>' % (pre, pre, pre))
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", xml(tipos))
        z.writestr("_rels/.rels", raiz)
        z.writestr("docProps/core.xml", CORE)
        for n in sorted(ficam):
            z.writestr(n, partes[n])
    return saida.getvalue()


def escolher(origem):
    """Passa a usar o cabeçalho e o rodapé deste .docx nas peças novas."""
    dados = so_papel(origem)
    PASTA.mkdir(parents=True, exist_ok=True)
    tmp = PASTA / "novo.tmp"
    tmp.write_bytes(dados)
    guardar()
    os.replace(tmp, PASTA / "MODELO.DOCX")


def guardar():
    """Papel em branco de novo. O timbrado anterior fica guardado com final .anterior."""
    for n in ("MODELO.DOCX", "timbrado.png"):
        if (PASTA / n).exists():
            os.replace(PASTA / n, PASTA / (n + ".anterior"))
