# -*- coding: utf-8 -*-
"""Leitura e gravação de .docx para o JustiEditor.

Regra principal: nada do arquivo original se perde em silêncio. O que o editor
não sabe editar (tabela, nota de rodapé, campo etc.) vira um objeto "opaco":
aparece como uma caixa no texto e volta para o arquivo com o XML original.
"""
import json
import os
import re
import shutil
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from lxml import etree
from PySide6.QtCore import QRectF, QSizeF, Qt, QUrl
from PySide6.QtGui import (QBrush, QColor, QFont, QImage, QPainter, QTextBlockFormat, QTextCharFormat,
                           QTextCursor, QTextDocument, QTextFormat, QTextFrameFormat, QTextImageFormat, QTextLength,
                           QTextTableCellFormat, QTextTableFormat)

import listas
import papel

PASTA = Path(__file__).resolve().parent

FONTE = "Bookman Old Style"
CORPO, TITULO = 12, 14
DPI = 96.0                    # o main() ajusta conforme a tela
ALTURA_LINHA = 1.0            # correção medida por calibrar(), para a linha ter a altura do Word
RODAPE_TIMBRADO = 2045        # rodapé do timbrado em twips, com a folga que o Word dá à última linha

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
XML = "http://www.w3.org/XML/1998/namespace"

_U = int(QTextFormat.Property.UserProperty)
P_XML, P_ORIG, P_ESTILO = _U + 1, _U + 2, _U + 3
P_FALSO = _U + 4        # parágrafo que só existe na tela, porque o Qt exige um antes de cada tabela
P_BORDA = _U + 5        # tabela: 1 = usuário pôs todas as bordas, 0 = tirou todas
P_TC, P_FUNDO = _U + 7, _U + 8      # célula: tcPr original; cores de fundo (atual, original)
P_FUNDO_ORIG = _U + 9
P_LINHA = _U + 6        # célula: trPr original da linha

ORDEM_TBL = ("tblStyle tblpPr tblOverlap bidiVisual tblStyleRowBandSize tblStyleColBandSize tblW jc tblCellSpacing "
             "tblInd tblBorders shd tblLayout tblCellMar tblLook tblCaption tblDescription").split()
ORDEM_TC = ("cnfStyle tcW gridSpan hMerge vMerge tcBorders shd noWrap tcMar textDirection tcFitText vAlign "
            "hideMark").split()
LADOS = ("Top", "Left", "Bottom", "Right")

ORDEM_P = ("pStyle keepNext keepLines pageBreakBefore framePr widowControl numPr suppressLineNumbers pBdr "
           "shd tabs suppressAutoHyphens kinsoku wordWrap overflowPunct topLinePunct autoSpaceDE autoSpaceDN "
           "bidi adjustRightInd snapToGrid spacing ind contextualSpacing mirrorIndents suppressOverlap jc "
           "textDirection textAlignment textboxTightWrap outlineLvl divId cnfStyle rPr sectPr pPrChange").split()
ORDEM_R = ("rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint noProof "
           "snapToGrid vanish webHidden color spacing w kern position sz szCs highlight u effect bdr shd "
           "fitText vertAlign rtl cs em lang eastAsianLayout specVanish oMath").split()
INVISIVEIS = {"bookmarkStart", "bookmarkEnd", "commentRangeStart", "commentRangeEnd", "permStart", "permEnd"}
DESCARTAVEIS = {"proofErr", "lastRenderedPageBreak"}
CORES = {"yellow": "#ffff00", "green": "#00ff00", "cyan": "#00ffff", "magenta": "#ff00ff", "blue": "#0000ff",
         "red": "#ff0000", "lightGray": "#c0c0c0", "darkGray": "#808080", "darkYellow": "#808000"}
NOMES = {cor: nome for nome, cor in CORES.items()}


class ErroDocumento(Exception):
    pass


def q(nome):
    return "{%s}%s" % (W, nome)


def px(twips):
    return twips * DPI / 1440.0


def tw(pixels):
    return int(round(pixels * 1440.0 / DPI))


def _local(el):
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _val(el, nome="val", padrao=None):
    return el.get(q(nome), padrao) if el is not None else padrao


def _num(v, padrao=0):
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return padrao


def _ligado(el):
    return _val(el, padrao="1") not in ("0", "false", "off", "none")


def _parse(dados):
    return etree.fromstring(dados, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))


def _texto(el):
    partes = []
    for x in el.iter():
        n = _local(x)
        if n == "t":
            partes.append(x.text or "")
        elif n in ("tab", "br"):
            partes.append(" ")
    return "".join(partes)


# ---------------------------------------------------------------- estilos

class Estilos:
    def __init__(self, partes):
        self.por_id, self.padrao_p = {}, None
        self.doc_p, self.doc_r = {}, {}
        self.tema = {}
        try:
            t = _parse(partes["word/theme/theme1.xml"])
            for grupo in ("major", "minor"):
                f = t.find(".//{%s}%sFont/{%s}latin" % (A, grupo, A))
                if f is not None:
                    self.tema[grupo] = f.get("typeface")
        except KeyError:
            pass
        if "word/styles.xml" not in partes:
            return
        raiz = _parse(partes["word/styles.xml"])
        self.doc_p = self.ler_p(raiz.find("%s/%s/%s" % (q("docDefaults"), q("pPrDefault"), q("pPr"))))
        self.doc_r = self.ler_r(raiz.find("%s/%s/%s" % (q("docDefaults"), q("rPrDefault"), q("rPr"))))
        for s in raiz.findall(q("style")):
            self.por_id[s.get(q("styleId"))] = s
            if s.get(q("type")) == "paragraph" and s.get(q("default")) in ("1", "true"):
                self.padrao_p = s.get(q("styleId"))

    def ler_p(self, el):
        d = {}
        if el is None:
            return d
        for f in el:
            n = _local(f)
            if n == "jc":
                d["jc"] = {"start": "left", "end": "right", "distribute": "both"}.get(_val(f), _val(f))
            elif n == "spacing":
                for k in ("before", "after", "line", "lineRule"):
                    if f.get(q(k)) is not None:
                        d[k] = f.get(q(k)) if k == "lineRule" else _num(f.get(q(k)))
            elif n == "ind":
                for k, outro in (("left", "start"), ("right", "end")):
                    v = f.get(q(k), f.get(q(outro)))
                    if v is not None:
                        d[k] = _num(v)
                if f.get(q("hanging")) is not None:
                    d["first"] = -_num(f.get(q("hanging")))
                elif f.get(q("firstLine")) is not None:
                    d["first"] = _num(f.get(q("firstLine")))
            elif n == "pageBreakBefore":
                d["quebra"] = _ligado(f)
            elif n == "numPr":
                if f.find(q("numId")) is not None:
                    d["numId"] = _num(_val(f.find(q("numId"))))
                if f.find(q("ilvl")) is not None:
                    d["ilvl"] = _num(_val(f.find(q("ilvl"))))
            elif n == "contextualSpacing":
                d["junto"] = _ligado(f)
            elif n in ("pBdr", "framePr", "shd"):
                d["enfeite"] = True
        return d

    def ler_r(self, el):
        d = {}
        if el is None:
            return d
        for f in el:
            n = _local(f)
            if n in ("b", "i", "caps", "strike"):
                d[n] = _ligado(f)
            elif n == "u":
                d["u"] = _val(f, padrao="single") != "none"
            elif n == "sz":
                d["sz"] = _num(_val(f), 24)
            elif n == "rFonts":
                tema = f.get(q("asciiTheme"))
                nome = self.tema.get(tema[:5]) if tema else f.get(q("ascii"))
                if nome:
                    d["fonte"] = nome
            elif n == "color":
                d["cor"] = _val(f)
            elif n == "highlight":
                d["realce"] = _val(f)
            elif n == "vertAlign":
                d["vert"] = _val(f)
        return d

    def cadeia(self, sid):
        """Soma o estilo e os estilos em que ele se baseia."""
        ids, p, r = [], {}, {}
        while sid in self.por_id and sid not in ids:
            ids.append(sid)
            sid = _val(self.por_id[sid].find(q("basedOn")))
        for i in reversed(ids):
            p.update(self.ler_p(self.por_id[i].find(q("pPr"))))
            r.update(self.ler_r(self.por_id[i].find(q("rPr"))))
        return p, r

    def paragrafo(self, ppr, tabela=({}, {}), numeracao=None):
        sid = _val(ppr.find(q("pStyle"))) if ppr is not None else None
        p, r = self.cadeia(sid or self.padrao_p)
        proprio = self.ler_p(ppr)
        d = {**self.doc_p, **tabela[0], **p, **proprio}
        num = d.get("numId")
        n = numeracao.nivel(num, d.get("ilvl", 0)) if num and numeracao else None
        if n is not None:
            # O recuo da lista vale mais que o do estilo, salvo quando a lista vem do próprio estilo.
            ind = {"left": n.left, "first": n.first}
            d = ({**self.doc_p, **tabela[0], **p, **ind, **proprio} if "numId" in proprio
                 else {**self.doc_p, **tabela[0], **ind, **p, **proprio})
        d["num"] = (num, d.get("ilvl", 0)) if n is not None else None
        d["num_perdido"] = bool(num) and (n is None or n.fmt not in listas.CONHECIDOS)
        return d, {**self.doc_r, **tabela[1], **r}

    def texto(self, base, rpr):
        r = dict(base)
        if rpr is not None:
            r.update(self.cadeia(_val(rpr.find(q("rStyle"))))[1])
            r.update(self.ler_r(rpr))
        return r


# ---------------------------------------------------------------- formatos

ALINHA = {"left": Qt.AlignmentFlag.AlignLeft, "center": Qt.AlignmentFlag.AlignHCenter,
          "right": Qt.AlignmentFlag.AlignRight, "both": Qt.AlignmentFlag.AlignJustify}


def formato_paragrafo(d):
    f = QTextBlockFormat()
    f.setAlignment(ALINHA.get(d.get("jc", "left"), ALINHA["left"]))
    f.setTopMargin(px(d.get("before", 0)))
    f.setBottomMargin(px(d.get("after", 0)))
    f.setLeftMargin(px(d.get("left", 0)))
    f.setRightMargin(px(d.get("right", 0)))
    f.setTextIndent(px(d.get("first", 0)))
    linha, regra = d.get("line", 240), d.get("lineRule", "auto")
    tipos = QTextBlockFormat.LineHeightTypes
    if regra == "exact":
        f.setLineHeight(px(linha), tipos.FixedHeight.value)
    elif regra == "atLeast":
        f.setLineHeight(px(linha), tipos.MinimumHeight.value)
    else:
        f.setLineHeight(linha / 2.4 * ALTURA_LINHA, tipos.ProportionalHeight.value)
    if d.get("num"):
        first = d.get("first", 0)
        f.setProperty(listas.P_NUM, d["num"][0])
        f.setProperty(listas.P_NIVEL, d["num"][1])
        f.setTextIndent(0 if first < 0 else px(first + 567))
        f.setProperty(listas.P_MARCA, float(px(-first if first < 0 else 567)))
        f.setProperty(listas.P_ESPERADO, d.get("left", 0))
    if d.get("quebra"):
        f.setPageBreakPolicy(QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore)
    return f


def calibrar():
    """O Word usa 14,08 pt por linha na Bookman 12. Mede quanto o Qt usa nesta máquina e compensa."""
    global ALTURA_LINHA
    ALTURA_LINHA = 1.0
    d = QTextDocument()
    d.setUseDesignMetrics(True)
    c = QTextCursor(d)
    c.setBlockFormat(formato_paragrafo({"line": 360}))
    c.insertText("Ág\u2028Ág\u2028Ág", formato_texto({"fonte": FONTE, "sz": 24}))
    d.documentLayout().documentSize()
    linhas = d.begin().layout()
    medida = linhas.lineAt(2).y() - linhas.lineAt(1).y()
    if medida > 0:
        ALTURA_LINHA = (14.08 * 1.5 * DPI / 72) / medida


def ler_formato_paragrafo(f):
    """Caminho inverso: do formato na tela para os valores do Word."""
    a = f.alignment()
    jc = "left"
    for nome in ("center", "right", "both"):
        if a & ALINHA[nome]:
            jc = nome
    tipos = QTextBlockFormat.LineHeightTypes
    t, h = f.lineHeightType(), f.lineHeight()
    if t == tipos.FixedHeight.value:
        linha, regra = tw(h), "exact"
    elif t == tipos.MinimumHeight.value:
        linha, regra = tw(h), "atLeast"
    elif t == tipos.ProportionalHeight.value:
        linha, regra = int(round(h * 2.4 / ALTURA_LINHA)), "auto"
    else:
        linha, regra = 240, "auto"
    return {"jc": jc, "before": tw(f.topMargin()), "after": tw(f.bottomMargin()), "line": linha,
            "lineRule": regra, "left": tw(f.leftMargin()), "right": tw(f.rightMargin()),
            "first": tw(f.textIndent()), "num": list(listas.de(f) or ()),
            "quebra": f.pageBreakPolicy() == QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore}


def formato_texto(d):
    f = QTextCharFormat()
    f.setFontFamilies([d.get("fonte") or FONTE])
    f.setFontPointSize(d.get("sz", 20) / 2.0)
    f.setFontWeight(QFont.Weight.Bold if d.get("b") else QFont.Weight.Normal)
    f.setFontItalic(bool(d.get("i")))
    f.setFontUnderline(bool(d.get("u")))
    f.setFontStrikeOut(bool(d.get("strike")))
    f.setFontCapitalization(QFont.Capitalization.AllUppercase if d.get("caps")
                            else QFont.Capitalization.MixedCase)
    cor = d.get("cor")
    f.setForeground(QColor("#" + cor) if cor and re.fullmatch("[0-9A-Fa-f]{6}", cor) else QColor("black"))
    f.setBackground(QColor(CORES[d["realce"]]) if d.get("realce") in CORES else QBrush(Qt.BrushStyle.NoBrush))
    posicao = QTextCharFormat.VerticalAlignment
    f.setVerticalAlignment({"superscript": posicao.AlignSuperScript, "subscript": posicao.AlignSubScript}.get(
        d.get("vert"), posicao.AlignNormal))
    return f


def _cor(pincel):
    """Cor em #rrggbb, ou None quando não há cor definida."""
    if pincel.style() == Qt.BrushStyle.NoBrush:
        return None
    return pincel.color().name()


def ler_formato_texto(f):
    familias = f.fontFamilies() or [FONTE]
    letra = _cor(f.foreground())
    fundo = None if f.hasProperty(P_FUNDO) else _cor(f.background())    # fundo da célula não é realce
    return {"fonte": familias[0], "sz": int(round((f.fontPointSize() or CORPO) * 2)),
            "b": f.fontWeight() >= 600, "i": f.fontItalic(), "u": f.fontUnderline(),
            "strike": f.fontStrikeOut(),
            "cor": letra[1:].upper() if letra else "000000", "realce": NOMES.get(fundo),
            "caps": f.fontCapitalization() == QFont.Capitalization.AllUppercase}


def _guardar(f, el, valores):
    """Anexa ao formato o XML original e os valores lidos, para gravar só o que mudou."""
    f.setProperty(P_XML, etree.tostring(el, encoding="unicode") if el is not None else "")
    f.setProperty(P_ORIG, json.dumps(valores))
    return f


def estilo_padrao(nome="texto"):
    """Padrão do escritório: (formato do parágrafo, formato do texto)."""
    p = {"jc": "both", "line": 360, "after": 200}
    r = {"fonte": FONTE, "sz": CORPO * 2}
    if nome == "celula":
        p.update(jc="left", line=240, after=0)
    if nome == "titulo":
        p.update(jc="center", before=200, after=300)
        r.update(sz=TITULO * 2, b=True, caps=True)
    elif nome == "subtitulo":
        p.update(before=240, after=160)
        r.update(b=True, caps=True)
    fp, fr = formato_paragrafo(p), formato_texto(r)
    fp.setProperty(P_ESTILO, nome)
    # Vazio apaga o que veio do arquivo quando o formato é mesclado por cima.
    fr.setProperty(P_XML, "")
    fr.setProperty(P_ORIG, "")
    return fp, fr


# ---------------------------------------------------------------- gravação de propriedades

def _por(pai, nome, ordem, **atributos):
    """Cria ou atualiza um filho na posição que o esquema do Word exige."""
    el = pai.find(q(nome))
    if el is None:
        el = etree.Element(q(nome))
        pos = ordem.index(nome)
        for i, f in enumerate(pai):
            n = _local(f)
            if n in ordem and ordem.index(n) > pos:
                pai.insert(i, el)
                break
        else:
            pai.append(el)
    for k, v in atributos.items():
        if v is None:
            el.attrib.pop(q(k), None)
        else:
            el.set(q(k), str(v))
    return el


def _base(f, nome, atual):
    """Devolve (elemento de propriedades, chaves alteradas em relação ao arquivo)."""
    xml, orig = f.property(P_XML), f.property(P_ORIG)
    el = _parse(xml.encode("utf-8")) if xml else etree.Element(q(nome), nsmap={"w": W})
    if not orig:
        return el, set(atual)
    orig = json.loads(orig)

    def mudou(k):
        a, b = atual[k], orig.get(k)
        if isinstance(a, int) and isinstance(b, int) and not isinstance(a, bool):
            return abs(a - b) > 1
        return a != b
    return el, {k for k in atual if mudou(k)}


def xml_texto(f):
    d = ler_formato_texto(f)
    el, m = _base(f, "rPr", d)
    if "fonte" in m:
        x = _por(el, "rFonts", ORDEM_R, ascii=d["fonte"], hAnsi=d["fonte"], cs=d["fonte"])
        for k in ("asciiTheme", "hAnsiTheme", "cstheme"):
            x.attrib.pop(q(k), None)
    for k in ("b", "i"):
        if k in m:
            v = None if d[k] else "0"
            _por(el, k, ORDEM_R, val=v)
            _por(el, k + "Cs", ORDEM_R, val=v)
    if "caps" in m:
        _por(el, "caps", ORDEM_R, val=None if d["caps"] else "0")
    if "strike" in m and (d["strike"] or f.property(P_ORIG)):
        _por(el, "strike", ORDEM_R, val=None if d["strike"] else "0")
    if "cor" in m and (d["cor"] != "000000" or f.property(P_ORIG)):
        x = _por(el, "color", ORDEM_R, val=d["cor"])
        for k in ("themeColor", "themeShade", "themeTint"):
            x.attrib.pop(q(k), None)
    if "realce" in m and (d["realce"] or f.property(P_ORIG)):
        _por(el, "highlight", ORDEM_R, val=d["realce"] or "none")
    if "sz" in m:
        _por(el, "sz", ORDEM_R, val=d["sz"])
        _por(el, "szCs", ORDEM_R, val=d["sz"])
    if "u" in m:
        _por(el, "u", ORDEM_R, val="single" if d["u"] else "none")
    return el


def xml_paragrafo(f, formato_marca):
    d = ler_formato_paragrafo(f)
    el, m = _base(f, "pPr", d)
    if "quebra" in m and (d["quebra"] or f.property(P_ORIG)):
        _por(el, "pageBreakBefore", ORDEM_P, val=None if d["quebra"] else "0")
    if m & {"before", "after", "line", "lineRule"}:
        x = _por(el, "spacing", ORDEM_P)
        for k in m & {"before", "after", "line", "lineRule"}:
            x.set(q(k), str(d[k]))
            if k in ("before", "after"):
                x.attrib.pop(q(k + "Autospacing"), None)
    lista = listas.de(f)
    if "num" in m and (lista or f.property(P_ORIG)):
        x = el.find(q("ind"))
        if x is not None:
            el.remove(x)
        x = _por(el, "numPr", ORDEM_P)
        for y in list(x):
            x.remove(y)
        if lista:
            etree.SubElement(x, q("ilvl")).set(q("val"), str(lista[1]))
        etree.SubElement(x, q("numId")).set(q("val"), str(lista[0] if lista else 0))
        m = m | {"left", "first"}
    if lista:
        m = m - {"first"}
        if d["left"] == f.property(listas.P_ESPERADO):
            m = m - {"left"}                        # a própria lista já define o recuo
        else:
            m = m | {"first"}
            d["first"] = -tw(f.property(listas.P_MARCA))
    if m & {"left", "right", "first"}:
        x = _por(el, "ind", ORDEM_P)
        for k in m & {"left", "right"}:
            x.attrib.pop(q({"left": "start", "right": "end"}[k]), None)
            x.set(q(k), str(d[k]))
        if "first" in m:
            x.attrib.pop(q("hanging"), None)
            x.attrib.pop(q("firstLine"), None)
            x.set(q("hanging" if d["first"] < 0 else "firstLine"), str(abs(d["first"])))
    if "jc" in m:
        _por(el, "jc", ORDEM_P, val=d["jc"])
    if not f.property(P_ORIG) and el.find(q("rPr")) is None:
        pos = _por(el, "rPr", ORDEM_P)
        for x in list(xml_texto(formato_marca)):
            pos.append(x)
    return el


# ---------------------------------------------------------------- tabelas

def formato_falso():
    fp = QTextBlockFormat()
    fp.setLineHeight(1, QTextBlockFormat.LineHeightTypes.FixedHeight.value)
    fp.setProperty(P_FALSO, 1)
    return fp, formato_texto({"fonte": FONTE, "sz": 2})


def formato_tabela(larguras, esquerda=0.0, cabecalho=0):
    """larguras em twips."""
    f = QTextTableFormat()
    f.setBorderCollapse(True)
    f.setBorder(0)
    f.setCellPadding(0)
    f.setCellSpacing(0)
    f.setMargin(0)
    f.setLeftMargin(esquerda)
    f.setHeaderRowCount(cabecalho)
    f.setColumnWidthConstraints([QTextLength(QTextLength.Type.FixedLength, px(x)) for x in larguras])
    return f


def formato_celula(lados, margem, fundo=None, vert=None):
    """lados = {"Top": elemento de borda do Word, True (borda simples) ou None, ...}"""
    f = QTextTableCellFormat()
    for lado in LADOS:
        x = lados.get(lado)
        tem = x is not None and x is not False and (x is True or _val(x) not in (None, "nil", "none"))
        esp = max(0.7, _num(_val(x, "sz"), 4) / 8 * DPI / 72) if tem and x is not True else 1.0
        cor = _val(x, "color") if tem and x is not True else None
        borda(f, lado, esp if tem else 0, cor)
        getattr(f, "set%sPadding" % lado)(px(margem.get(lado.lower(), 0)))
    pintar(f, fundo if fundo and re.fullmatch("[0-9A-Fa-f]{6}", fundo) else None)
    posicao = QTextCharFormat.VerticalAlignment
    f.setVerticalAlignment({"center": posicao.AlignMiddle, "bottom": posicao.AlignBottom}.get(vert, posicao.AlignTop))
    return f


def borda(f, lado, espessura, cor=None):
    estilo = QTextFrameFormat.BorderStyle
    getattr(f, "set%sBorder" % lado)(espessura)
    getattr(f, "set%sBorderStyle" % lado)(estilo.BorderStyle_Solid if espessura else estilo.BorderStyle_None)
    preto = not cor or not re.fullmatch("[0-9A-Fa-f]{6}", cor)
    getattr(f, "set%sBorderBrush" % lado)(QBrush(QColor("black" if preto else "#" + cor)))


def cor_fundo(f):
    return f.property(P_FUNDO) or None


def pintar(f, cor):
    f.setProperty(P_FUNDO, (cor or "").upper())
    if cor:
        f.setBackground(QColor("#" + cor))
    else:
        f.clearBackground()


# No Qt o formato da célula e a marca do primeiro parágrafo dela são a mesma coisa. Estas três funções
# evitam que um apague o outro, e que o texto digitado herde fundo e bordas da célula.
def por_celula(cel, f):
    f.setTableCellRowSpan(cel.rowSpan())
    f.setTableCellColumnSpan(cel.columnSpan())
    cel.setFormat(f)


def marcar(c, fr, cel=None):
    """setBlockCharFormat que respeita a célula. Em tabela criada no mesmo passo do Desfazer é preciso
    informar a célula, porque o cursor ainda não a enxerga."""
    if cel is None and c.currentTable() is not None:
        cel = c.currentTable().cellAt(c)
    if cel is None or cel.firstPosition() != c.block().position():
        c.setBlockCharFormat(fr)
        return
    fr = QTextCharFormat(fr)
    fr.clearBackground()
    fr.clearProperty(QTextFormat.Property.TextVerticalAlignment.value)
    f = cel.format()
    f.merge(fr)
    por_celula(cel, f)


def sem_celula(f):
    """Formato de letra sem o que é da célula."""
    if not f.hasProperty(P_FUNDO):
        return f
    f = QTextCharFormat(f)
    f.clearBackground()
    for p in list(f.properties()):
        if 0x4800 <= p < 0x5000 or p in (P_TC, P_FUNDO, P_FUNDO_ORIG, P_LINHA):
            f.clearProperty(p)
    f.clearProperty(QTextFormat.Property.TextVerticalAlignment.value)
    f.clearProperty(QTextFormat.Property.ObjectType.value)
    return f


def larguras(t):
    """Larguras das colunas em twips."""
    return [tw(x.rawValue()) for x in t.format().columnWidthConstraints()]


# ---------------------------------------------------------------- documento

class Documento:
    """Um .docx aberto: o QTextDocument da tela mais tudo que precisa voltar ao arquivo."""

    def __init__(self, caminho=None):
        self.caminho = Path(caminho) if caminho else None
        self.confirmado = None    # arquivo que o usuário mandou salvar nesta sessão
        self.original = None      # cópia do arquivo como estava antes da primeira gravação desta sessão
        self._mtime = None
        self.id = uuid.uuid4().hex
        self.nascido = None if caminho else datetime.now(timezone.utc)     # peça nova: não vale a data do timbrado
        self.opacos = {}
        self.figuras = {}         # nome do opaco -> (largura, altura) gravadas no XML
        self.midias = {}          # rId -> (nome da parte, bytes), imagens postas nesta sessão
        self.limitacoes = set()   # o que existe no arquivo e a tela não mostra com fidelidade
        origem = self.caminho or papel.modelo()
        try:
            with zipfile.ZipFile(origem) as z:
                self.itens = [(i, z.read(i.filename)) for i in z.infolist()]
            if self.caminho:
                self._mtime = self.caminho.stat().st_mtime_ns
        except (zipfile.BadZipFile, KeyError):
            raise ErroDocumento("Este arquivo não é um .docx válido. Se for .doc antigo, "
                                "abra no Word ou no LibreOffice e salve como .docx.")
        except OSError as e:
            raise ErroDocumento("Não consegui abrir o arquivo:\n%s" % e)
        self.partes = {i.filename: d for i, d in self.itens}
        try:
            self.raiz = _parse(self.partes["word/document.xml"])
            self.corpo = self.raiz.find(q("body"))
            if self.corpo is None:
                raise KeyError
        except (KeyError, etree.XMLSyntaxError):
            raise ErroDocumento("O arquivo não tem o conteúdo esperado de um .docx.")
        self.rels = {}
        if "word/_rels/document.xml.rels" in self.partes:
            for r in _parse(self.partes["word/_rels/document.xml.rels"]):
                self.rels[r.get("Id")] = r.get("Target", "")
        self.estilos = Estilos(self.partes)
        self.numeracao = listas.Numeracao(self.partes.get("word/numbering.xml"))
        self.base_tabela, self.tabela_antes = ({}, {}), None
        self._rotulos = (None, {})
        m = re.search(rb'compatibilityMode"[^>]*w:val="(\d+)"', self.partes.get("word/settings.xml", b""))
        self.desvio_tabela = 0 if m and int(m.group(1)) >= 15 else 108   # Word antigo põe a tabela mais à esquerda
        # _GoBack é só a última posição do cursor no Word, não faz falta.
        goback = {x.get(q("id")) for x in self.raiz.iter(q("bookmarkStart")) if x.get(q("name")) == "_GoBack"}
        for x in list(self.raiz.iter(q("bookmarkStart"), q("bookmarkEnd"))):
            if x.get(q("id")) in goback:
                x.getparent().remove(x)
        self._ler_pagina()

        self.texto = QTextDocument()
        self.texto.setUndoRedoEnabled(False)
        self.texto.setUseDesignMetrics(True)
        fonte = QFont(FONTE)
        fonte.setPointSize(CORPO)
        self.texto.setDefaultFont(fonte)
        opcao = self.texto.defaultTextOption()
        opcao.setTabStopDistance(px(708))
        self.texto.setDefaultTextOption(opcao)
        self._carregar()
        self.aplicar_pagina()
        self.texto.setUndoRedoEnabled(True)
        self.texto.setModified(False)

    # ---- página
    def _ler_pagina(self):
        self.sect = self.corpo.find(q("sectPr"))
        tam = self.sect.find(q("pgSz")) if self.sect is not None else None
        mar = self.sect.find(q("pgMar")) if self.sect is not None else None
        self.largura, self.altura = _num(_val(tam, "w"), 11906), _num(_val(tam, "h"), 16838)
        self.margens = {k: abs(_num(_val(mar, k), 1701)) for k in ("top", "right", "bottom", "left")}
        # É o timbrado do escritório quando traz as mesmas imagens do modelo.
        with zipfile.ZipFile(papel.modelo()) as z:
            midias = {z.read(n) for n in z.namelist() if n.startswith("word/media/")}
        self.timbrado = bool(midias) and midias <= set(self.partes.values()) and papel.imagem() is not None
        self.timbre = None
        if self.timbrado:
            self.margens["bottom"] = max(self.margens["bottom"], RODAPE_TIMBRADO)
        elif self.sect is not None:
            import timbre
            try:
                self.timbre = timbre.Timbre(self)
                self.margens["top"], self.margens["bottom"] = self.timbre.topo, self.timbre.base
                falta = bool(self.timbre.faltou)
            except Exception:                       # o desenho nunca impede de abrir a peça
                self.timbre, falta = None, True
            if falta:
                self.limitacoes.add("cabeçalho ou rodapé")

    def aplicar_pagina(self):
        self.texto.setPageSize(QSizeF(px(self.largura), px(self.altura)))
        quadro = self.texto.rootFrame()
        f = quadro.frameFormat()
        f.setMargin(0)
        f.setTopMargin(px(self.margens["top"]))
        f.setBottomMargin(px(self.margens["bottom"]))
        f.setLeftMargin(px(self.margens["left"]))
        f.setRightMargin(px(self.margens["right"]))
        quadro.setFrameFormat(f)

    # ---- leitura
    def _carregar(self):
        self.cur = QTextCursor(self.texto)
        self.primeiro, self.quebra = True, False
        self.fp_atual = self.marca_atual = None
        soltos = []
        for el in self.corpo:
            n = _local(el)
            if el is self.sect or not n or n in DESCARTAVEIS:
                continue
            if n in INVISIVEIS:
                soltos.append(el)
            elif n == "p":
                self._paragrafo(el, soltos)
                soltos = []
            elif n == "tbl" and self._tabela(el, soltos):
                soltos = []
            else:
                rotulo = {"tbl": "tabela", "sdt": "bloco de conteúdo"}.get(n, "conteúdo especial")
                self._bloco(*estilo_padrao())
                self._opaco(el, rotulo, bloco=True)
        if self.primeiro and self.texto.blockCount() > 1:    # terminou em tabela
            self._bloco(*estilo_padrao())
        elif self.primeiro or self.caminho is None:
            self.cur.select(QTextCursor.SelectionType.Document)
            fp, fr = estilo_padrao()
            self.cur.setBlockFormat(fp)
            self.cur.setBlockCharFormat(fr)
            self.cur.setCharFormat(fr)
        for el in soltos:
            if self.caminho:
                self._opaco(el, "")

    def _bloco(self, fp, fr):
        if self.tabela_antes is not None:           # o Qt ignora o espaço antes de quem vem após a tabela
            f = self.tabela_antes.format()
            f.setBottomMargin(fp.topMargin())
            self.tabela_antes.setFormat(f)
            self.tabela_antes = None
        if self.quebra:
            fp.setPageBreakPolicy(QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore)
            self.quebra = False
        if self.primeiro:
            self.cur.setBlockFormat(fp)
            marcar(self.cur, fr)
            self.primeiro = False
        else:
            self.cur.insertBlock(fp, fr)

    def _paragrafo(self, p, soltos):
        ppr = p.find(q("pPr"))
        secao = ppr.find(q("sectPr")) if ppr is not None else None
        if secao is not None and not soltos and all(_local(x) in ("pPr", "") or _local(x) in DESCARTAVEIS for x in p):
            self.limitacoes.add("mais de uma seção")
            self._bloco(*estilo_padrao())
            self._opaco(p, "quebra de seção", bloco=True)
            return
        if secao is not None:
            ppr.remove(secao)
        vp, vr = self.estilos.paragrafo(ppr, self.base_tabela, self.numeracao)
        if vp.get("num_perdido"):
            self.limitacoes.add("numeração especial")
        if vp.get("junto"):                         # sem espaço entre parágrafos do mesmo estilo
            def estilo(x):
                return _val(x.find("%s/%s" % (q("pPr"), q("pStyle")))) if x is not None and _local(x) == "p" else 0
            if estilo(p.getnext()) == estilo(p):
                vp["after"] = 0
            if estilo(p.getprevious()) == estilo(p):
                vp["before"] = 0
        if vp.get("enfeite"):
            self.limitacoes.add("borda ou fundo de parágrafo")
        fp = formato_paragrafo(vp)
        _guardar(fp, ppr, ler_formato_paragrafo(fp))
        marca = formato_texto(self.estilos.texto(vr, ppr.find(q("rPr")) if ppr is not None else None))
        self._bloco(QTextBlockFormat(fp), marca)
        self.fp_atual, self.marca_atual = fp, marca
        for el in soltos:
            self._opaco(el, "")

        # Campo complexo (begin ... end) ocupa vários runs: vai inteiro para um opaco só.
        campo, nivel = [], 0
        for f in p:
            n = _local(f)
            if not n or n in DESCARTAVEIS or n == "pPr":
                continue
            tipos = [_val(x, "fldCharType") for x in f.iter(q("fldChar"))]
            if nivel or "begin" in tipos:
                campo.append(f)
                nivel += tipos.count("begin") - tipos.count("end")
                if nivel <= 0:
                    self._opaco(campo, "campo")
                    campo, nivel = [], 0
            elif n == "r":
                self._run(f, vr)
            elif n in INVISIVEIS:
                self._opaco(f, "")
            else:
                rotulo = {"hyperlink": "link", "ins": "inserção revisada", "del": "exclusão revisada"}
                self._opaco(f, rotulo.get(n, "conteúdo especial"))
        if campo:
            self._opaco(campo, "campo")
        if secao is not None:
            self.limitacoes.add("mais de uma seção")
            el = etree.Element(q("p"), nsmap={"w": W})
            etree.SubElement(el, q("pPr")).append(secao)
            self._bloco(*estilo_padrao())
            self._opaco(el, "quebra de seção", bloco=True)

    # ---- tabelas
    @staticmethod
    def _tabela_simples(tbl):
        """A tabela cabe no que o editor sabe editar? Senão ela fica como caixa cinza."""
        for x in tbl:
            if _local(x) not in ("tblPr", "tblGrid", "tr", "") and _local(x) not in INVISIVEIS:
                return False
        if not tbl.findall(q("tr")):
            return False
        for tr in tbl.findall(q("tr")):
            trpr = tr.find(q("trPr"))
            if trpr is not None and any(_local(x) in ("gridBefore", "gridAfter", "ins", "del") for x in trpr):
                return False
            for tc in tr:
                if _local(tc) not in ("tc", "trPr", "tblPrEx", "") and _local(tc) not in INVISIVEIS:
                    return False
                if _local(tc) == "tc" and any(_local(x) not in ("tcPr", "p", "") and _local(x) not in INVISIVEIS
                                              for x in tc):
                    return False
        return True

    def _tabela(self, tbl, soltos):
        if not self._tabela_simples(tbl):
            return False
        linhas, grade = tbl.findall(q("tr")), []        # grade: por linha, [(tc, coluna, span, continua)]
        for tr in linhas:
            col, fila = 0, []
            for tc in tr.findall(q("tc")):
                pr = tc.find(q("tcPr"))
                span = max(1, _num(_val(pr.find(q("gridSpan"))) if pr is not None else 1, 1))
                vm = pr.find(q("vMerge")) if pr is not None else None
                if pr is not None and pr.find(q("hMerge")) is not None:
                    return False
                fila.append((tc, col, span, vm is not None and _val(vm, padrao="continue") != "restart"))
                col += span
            grade.append((fila, col))
        ncol = grade[0][1]
        if any(n != ncol for _, n in grade) or not ncol:
            return False
        larg = [_num(_val(g, "w")) for g in tbl.findall("%s/%s" % (q("tblGrid"), q("gridCol")))]
        if len(larg) != ncol or min(larg) <= 0:
            util = self.largura - self.margens["left"] - self.margens["right"]
            larg = [util // ncol] * ncol
        pr = tbl.find(q("tblPr"))
        base_p, base_r, bordas, margem = {}, {}, {}, {"top": 0, "left": 108, "bottom": 0, "right": 108}
        ids, sid = [], _val(pr.find(q("tblStyle"))) if pr is not None else None
        while sid in self.estilos.por_id and sid not in ids:
            ids.append(sid)
            sid = _val(self.estilos.por_id[sid].find(q("basedOn")))
        fontes = [self.estilos.por_id[i] for i in reversed(ids)]
        for e in fontes:
            base_p.update(self.estilos.ler_p(e.find(q("pPr"))))
            base_r.update(self.estilos.ler_r(e.find(q("rPr"))))
            if e.find(q("tblStylePr")) is not None:
                self.limitacoes.add("estilo de tabela colorido")
        for e in [x.find(q("tblPr")) for x in fontes] + [pr]:
            if e is None:
                continue
            for x in e.findall("%s/*" % q("tblBorders")):
                bordas[_local(x)] = x
            for x in e.findall("%s/*" % q("tblCellMar")):
                margem[{"start": "left", "end": "right"}.get(_local(x), _local(x))] = _num(_val(x, "w"))
        if pr is not None and pr.find(q("tblpPr")) is not None:
            self.limitacoes.add("tabela com posição livre")
        cab = 0
        for tr in linhas:
            if tr.find("%s/%s" % (q("trPr"), q("tblHeader"))) is None:
                break
            cab += 1
        ind = _num(_val(pr.find(q("tblInd")), "w")) if pr is not None else 0
        jc = _val(pr.find(q("jc"))) if pr is not None else None
        if self.quebra or self.primeiro:
            self._falso()
        t = self.cur.insertTable(len(linhas), ncol, formato_tabela(larg, px(ind - self.desvio_tabela), cab))
        f = t.format()
        if jc in ("center", "right", "end"):
            f.setAlignment(ALINHA["center" if jc == "center" else "right"])
            f.setLeftMargin(0)
        f.setProperty(P_XML, etree.tostring(pr, encoding="unicode") if pr is not None else "")
        f.setProperty(P_ORIG, json.dumps({"larg": larg, "cab": cab, "linhas": len(linhas)}))
        t.setFormat(f)
        # Mesclas primeiro, conteúdo depois.
        for i, (fila, _) in enumerate(grade):
            for tc, col, span, continua in fila:
                if continua:
                    continue
                alt = 1
                while i + alt < len(grade) and any(c == col and s == span and cont
                                                   for _, c, s, cont in grade[i + alt][0]):
                    alt += 1
                if alt > 1 or span > 1:
                    t.mergeCells(i, col, alt, span)
        fora, self.base_tabela = (self.cur, self.fp_atual, self.marca_atual), (base_p, base_r)
        n = len(linhas)
        for i, (fila, _) in enumerate(grade):
            trpr = linhas[i].find(q("trPr"))
            if trpr is not None and _num(_val(trpr.find(q("trHeight")))) > 600:
                self.limitacoes.add("altura de linha fixa em tabela")
            for tc, col, span, continua in fila:
                cel = t.cellAt(i, col)
                if cel.row() != i or cel.column() != col:
                    continue
                tcpr = tc.find(q("tcPr"))
                fim = i + cel.rowSpan()
                lados = {"Top": bordas.get("top" if i == 0 else "insideH"),
                         "Bottom": bordas.get("bottom" if fim == n else "insideH"),
                         "Left": bordas.get("left", bordas.get("start")) if col == 0 else bordas.get("insideV"),
                         "Right": bordas.get("right", bordas.get("end")) if col + span == ncol
                         else bordas.get("insideV")}
                mg, fundo, vert = dict(margem), None, None
                if tcpr is not None:
                    for x in tcpr.findall("%s/*" % q("tcBorders")):
                        nome = {"start": "Left", "end": "Right"}.get(_local(x), _local(x).capitalize())
                        if nome in lados:
                            lados[nome] = x
                    for x in tcpr.findall("%s/*" % q("tcMar")):
                        mg[{"start": "left", "end": "right"}.get(_local(x), _local(x))] = _num(_val(x, "w"))
                    fundo = _val(tcpr.find(q("shd")), "fill")
                    vert = _val(tcpr.find(q("vAlign")))
                cf = formato_celula(lados, mg, fundo, vert)
                cf.setProperty(P_TC, etree.tostring(tcpr, encoding="unicode") if tcpr is not None else "")
                cf.setProperty(P_FUNDO_ORIG, cor_fundo(cf) or "")
                cf.setProperty(P_LINHA, etree.tostring(trpr, encoding="unicode") if trpr is not None else "")
                por_celula(cel, cf)
                self.cur, self.primeiro = cel.firstCursorPosition(), True
                presos = soltos
                soltos = []
                for x in tc:
                    if _local(x) in INVISIVEIS:
                        presos.append(x)
                    elif _local(x) == "p":
                        self._paragrafo(x, presos)
                        self.quebra, presos = False, []
        self.base_tabela = ({}, {})
        self.cur, self.fp_atual, self.marca_atual = fora
        self.cur.setPosition(t.lastPosition() + 1)
        self.primeiro, self.tabela_antes = True, t
        return True

    def _falso(self):
        """Parágrafo de 1 ponto que o Qt exige antes da tabela. Não vai para o arquivo."""
        fp, fr = formato_falso()
        self._bloco(fp, fr)

    def _run(self, r, base):
        rpr = r.find(q("rPr"))
        valores = self.estilos.texto(base, rpr)
        cf = formato_texto(valores)
        _guardar(cf, rpr, ler_formato_texto(cf))
        self.cf_atual = cf
        for f in r:
            n = _local(f)
            if not n or n == "rPr" or n in DESCARTAVEIS:
                continue
            texto = None
            if n == "t":
                # O XML do Word trata quebra de linha dentro do texto como espaço.
                texto = re.sub(r"[\r\n]+", " ", f.text or "")
                if f.get("{%s}space" % XML) != "preserve":
                    texto = texto.strip(" ")
            elif n in ("tab", "ptab"):
                texto = "\t"
            elif n == "cr" or (n == "br" and _val(f, "type", "textWrapping") == "textWrapping"):
                texto = "\u2028"
            elif n == "noBreakHyphen":
                texto = "\u2011"
            elif n == "softHyphen":
                texto = "\u00ad"
            elif n == "br" and _val(f, "type") == "page":
                self._quebra_pagina(f)
                continue
            if texto is not None:
                self.cur.insertText(texto, cf)
                continue
            so = etree.Element(q("r"), nsmap=r.nsmap)
            if rpr is not None:
                so.append(_parse(etree.tostring(rpr)))
            so.append(_parse(etree.tostring(f)))
            if n == "drawing" and self._imagem(f, so):
                continue
            rotulo = {"footnoteReference": "nota de rodapé", "endnoteReference": "nota de fim",
                      "drawing": "desenho", "pict": "desenho", "AlternateContent": "desenho",
                      "commentReference": "comentário"}.get(n, "conteúdo especial")
            self._opaco(so, rotulo)

    def _quebra_pagina(self, br):
        resto = False
        el = br
        while el is not None and _local(el) != "p":
            for s in el.itersiblings():
                if _local(s) == "r" or _local(el) == "br":
                    resto = resto or _local(s) not in DESCARTAVEIS
            el = el.getparent()
        self.quebra = True
        if resto:
            fp = QTextBlockFormat(self.fp_atual)
            self._bloco(fp, self.marca_atual)

    def _imagem(self, desenho, run):
        """Mostra a figura de verdade. Devolve False se não der."""
        blip = desenho.find(".//{%s}blip" % A)
        ext = desenho.find(".//{%s}extent" % WP)
        alvo = self.rels.get(blip.get("{%s}embed" % R), "") if blip is not None else ""
        img = QImage.fromData(self.partes.get("word/" + alvo.lstrip("/"), b""))
        if img.isNull() or ext is None:
            return False
        if desenho.find("{%s}inline" % WP) is None or desenho.find(".//{%s}srcRect" % A) is not None:
            self.limitacoes.add("imagem com posição livre ou recorte")
            editavel = False
        else:
            editavel = True
        larg, alt = _num(ext.get("cx")) / 914400 * DPI, _num(ext.get("cy")) / 914400 * DPI
        nome = self._inserir(run, img, larg, alt, False)
        if editavel:
            self.figuras[nome] = (larg, alt)
        return True

    def nova_figura(self, img, dados, ext, larg, alt):
        """Registra uma imagem nova e devolve o formato pronto para entrar no texto."""
        marca = uuid.uuid4().hex[:12]
        rid, num = "rIdJE" + marca, int(marca[:7], 16) + 1
        self.midias[rid] = ("word/media/je_%s.%s" % (marca, ext), dados)
        cx, cy = (int(round(v / DPI * 914400)) for v in (larg, alt))
        run = _parse((
            '<w:r xmlns:w="%s" xmlns:wp="%s" xmlns:a="%s" xmlns:pic="%s" xmlns:r="%s"><w:drawing>'
            '<wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="%d" cy="%d"/>'
            '<wp:docPr id="%d" name="Imagem %d"/><wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/>'
            '</wp:cNvGraphicFramePr><a:graphic><a:graphicData uri="%s"><pic:pic><pic:nvPicPr>'
            '<pic:cNvPr id="0" name="je_%s.%s"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="%s"/>'
            '<a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/>'
            '<a:ext cx="%d" cy="%d"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
            '</a:graphicData></a:graphic></wp:inline></w:drawing></w:r>'
            % (W, WP, A, PIC, R, cx, cy, num, num, PIC, marca, ext, rid, cx, cy)).encode("utf-8"))
        f = self._formato_opaco(run, img, larg, alt, False)
        self.figuras[f.name()] = (larg, alt)
        return f

    def _xml_figura(self, xml, nome, f):
        """Atualiza no XML o tamanho que a imagem tem na tela."""
        el = _parse(xml)
        if nome in self.figuras:
            larg, alt = self.figuras[nome]
            if abs(f.width() - larg) > 0.6 or abs(f.height() - alt) > 0.6:
                novo = {"cx": str(int(round(f.width() / DPI * 914400))),
                        "cy": str(int(round(f.height() / DPI * 914400)))}
                for x in (el.find(".//{%s}extent" % WP), el.find(".//{%s}xfrm/{%s}ext" % (A, A))):
                    if x is not None:
                        x.attrib.update(novo)
                efeito = el.find(".//{%s}effectExtent" % WP)
                if efeito is not None:
                    efeito.getparent().remove(efeito)
        return el

    def _partes_imagens(self, xml):
        """Acerta mídia, relações e tipos: entram as imagens usadas, saem as que não aparecem mais.

        Sair de verdade importa: uma imagem recortada para esconder um dado não pode
        continuar inteira dentro do arquivo.
        """
        texto = xml.decode("utf-8")
        nome_rels = "word/_rels/document.xml.rels"
        ns = "http://schemas.openxmlformats.org/package/2006/relationships"
        rels = _parse(self.partes[nome_rels]) if nome_rels in self.partes else etree.Element(
            "{%s}Relationships" % ns, nsmap={None: ns})
        outras = b"".join(d for n, d in self.partes.items() if n.endswith(".rels") and n != nome_rels).decode("utf-8")
        ficam, saem = set(), set()
        for x in list(rels):
            if not x.get("Type", "").endswith("/image") or x.get("TargetMode") == "External":
                continue
            parte = "word/" + x.get("Target", "").lstrip("/")
            if '"%s"' % x.get("Id") in texto:
                ficam.add(parte)
            else:
                rels.remove(x)
                if parte.rsplit("/", 1)[-1] not in outras:
                    saem.add(parte)
        tipos = _parse(self.partes["[Content_Types].xml"])
        ct = etree.QName(tipos).namespace
        tem = {x.get("Extension", "").lower() for x in tipos}
        novas = {}
        for rid, (parte, dados) in self.midias.items():
            if '"%s"' % rid not in texto:
                continue
            novas[parte] = dados
            etree.SubElement(rels, "{%s}Relationship" % ns, Id=rid, Type=R + "/image", Target=parte[5:])
            ext = parte.rsplit(".", 1)[-1]
            if ext not in tem:
                tem.add(ext)
                tipos.insert(0, etree.Element("{%s}Default" % ct, Extension=ext, ContentType="image/" + ext))

        def pronto(el):
            return etree.tostring(el, xml_declaration=True, encoding="UTF-8", standalone=True)
        return {nome_rels: pronto(rels), "[Content_Types].xml": pronto(tipos), **novas}, saem - ficam

    def _opaco(self, el, rotulo, bloco=False):
        """Guarda o XML e põe no texto uma caixa cinza com a descrição."""
        if not rotulo:
            img = QImage(1, 1, QImage.Format.Format_ARGB32)
            img.fill(0)
            self._inserir(el, img, 1, 1, bloco)
            return
        self.limitacoes.add(rotulo)
        lista = el if isinstance(el, list) else [el]
        if rotulo == "tabela":
            linhas = [" | ".join(_texto(c).strip() for c in tr.findall(q("tc"))) for tr in el.findall(q("tr"))]
            if len(linhas) > 12:
                linhas = linhas[:12] + ["(e mais %d linhas)" % (len(linhas) - 12)]
        else:
            linhas = [" ".join(_texto(x) for x in lista).strip()]
        topo = "[%s]" % rotulo
        if bloco:
            linhas = [topo + " mantida como está no arquivo" if rotulo == "tabela" else topo] + linhas
        elif rotulo in ("link", "campo", "inserção revisada") and linhas[0]:
            linhas = [linhas[0]]
        else:
            linhas = [(topo + " " + linhas[0]).strip()]
        linhas = [x for x in linhas if x]
        util = px(self.largura - self.margens["left"] - self.margens["right"]) - 4
        fonte = QFont(FONTE)
        fonte.setPixelSize(int(DPI / 72 * (9 if bloco else 11)))
        medidor = QImage(1, 1, QImage.Format.Format_ARGB32)
        pt = QPainter(medidor)
        pt.setFont(fonte)
        fm = pt.fontMetrics()
        larg = util if bloco else min(util, max(fm.horizontalAdvance(x) for x in linhas) + 8)
        linhas = [fm.elidedText(x, Qt.TextElideMode.ElideRight, int(larg - 6)) for x in linhas]
        alt = fm.height() * len(linhas) + (8 if bloco else 0)
        pt.end()
        img = QImage(int(larg * 2), int(alt * 2), QImage.Format.Format_ARGB32)
        img.fill(QColor("#e8edf3"))
        pt = QPainter(img)
        pt.scale(2, 2)
        pt.setFont(fonte)
        pt.setPen(QColor("#33475b"))
        for i, x in enumerate(linhas):
            pt.drawText(QRectF(4, (4 if bloco else 0) + i * fm.height(), larg, fm.height()), x)
        pt.end()
        self._inserir(el, img, larg, alt, bloco)

    def _inserir(self, *args):
        f = self._formato_opaco(*args)
        self.cur.insertImage(f)
        return f.name()

    def _formato_opaco(self, el, img, larg, alt, bloco):
        nome = "opaco:" + uuid.uuid4().hex
        lista = el if isinstance(el, list) else [el]
        self.opacos[nome] = ([etree.tostring(x, with_tail=False) for x in lista], bloco)
        self.texto.addResource(QTextDocument.ResourceType.ImageResource.value, QUrl(nome), img)
        f = QTextImageFormat()
        f.merge(estilo_padrao()[1])
        f.setName(nome)
        f.setWidth(larg)
        f.setHeight(alt)
        return f

    # ---- gravação
    def _runs(self, texto, f):
        """Transforma um trecho de texto em um <w:r>."""
        r = etree.Element(q("r"), nsmap={"w": W})
        rpr = xml_texto(f)
        if len(rpr):
            r.append(rpr)
        for parte in re.split("([\t\u2028\u2011\u00ad])", texto):
            parte = re.sub("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", parte)
            if not parte:
                continue
            nome = {"\t": "tab", "\u2028": "br", "\u2011": "noBreakHyphen", "\u00ad": "softHyphen"}.get(parte)
            if nome:
                etree.SubElement(r, q(nome))
            else:
                t = etree.SubElement(r, q("t"))
                t.text = parte
                t.set("{%s}space" % XML, "preserve")
        return r

    def _novo_corpo(self, b=None, ate=None):
        """Parágrafos e tabelas a partir do bloco b (dentro de célula, até a posição ate)."""
        saida, celula = [], b is not None
        b = b or self.texto.begin()
        while b.isValid() and (ate is None or b.position() <= ate):
            if not celula:
                t = QTextCursor(b).currentTable()
                if t is not None:
                    saida.append(self._xml_tabela(t))
                    b = self.texto.findBlock(t.lastPosition() + 1)
                    continue
                if (b.blockFormat().property(P_FALSO) and not b.text()
                        and b.blockFormat().pageBreakPolicy() != QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore):
                    b = b.next()
                    continue
            def paragrafo():
                el = etree.Element(q("p"), nsmap={"w": W})
                ppr = xml_paragrafo(b.blockFormat(), b.charFormat())
                if len(ppr):
                    el.append(ppr)
                return el
            p, teve_bloco, conteudo = paragrafo(), False, False
            it = b.begin()
            while not it.atEnd():
                frag = it.fragment()
                f = frag.charFormat()
                for parte in re.split("(\ufffc)", frag.text()):
                    if not parte:
                        continue
                    if parte != "\ufffc":
                        p.append(self._runs(parte, f))
                        conteudo = True
                        continue
                    nome = f.toImageFormat().name() if f.isImageFormat() else ""
                    guardado = self.opacos.get(nome)
                    if guardado is None:
                        continue
                    xmls, bloco = guardado
                    if bloco:
                        if conteudo:
                            saida.append(p)
                        saida.extend(_parse(x) for x in xmls)
                        p, conteudo, teve_bloco = paragrafo(), False, True
                    else:
                        for x in xmls:
                            p.append(self._xml_figura(x, nome, f.toImageFormat()))
                        conteudo = True
                it += 1
            if conteudo or not teve_bloco:
                saida.append(p)
            b = b.next()
        if not saida or _local(saida[-1]) == "tbl":
            saida.append(etree.Element(q("p"), nsmap={"w": W}))
        return saida

    def _xml_tabela(self, t):
        f = t.format()
        larg, orig = larguras(t), json.loads(f.property(P_ORIG) or "{}")
        mudou = larg != orig.get("larg")
        xml = f.property(P_XML)
        tbl = etree.Element(q("tbl"), nsmap={"w": W})
        pr = _parse(xml.encode("utf-8")) if xml else etree.Element(q("tblPr"))
        tbl.append(pr)
        if mudou:
            _por(pr, "tblW", ORDEM_TBL, w=sum(larg), type="dxa")
            _por(pr, "tblLayout", ORDEM_TBL, type="fixed")
        if not xml:
            _por(pr, "tblInd", ORDEM_TBL, w=tw(f.leftMargin()) + self.desvio_tabela, type="dxa")
            mar = _por(pr, "tblCellMar", ORDEM_TBL)
            for lado, w in (("top", 40), ("left", 108), ("bottom", 40), ("right", 108)):
                x = etree.SubElement(mar, q(lado))
                x.set(q("w"), str(w))
                x.set(q("type"), "dxa")
        bordas = f.property(P_BORDA)
        if bordas is not None:
            x = _por(pr, "tblBorders", ORDEM_TBL)
            for y in list(x):
                x.remove(y)
            for lado in ("top", "left", "bottom", "right", "insideH", "insideV"):
                y = etree.SubElement(x, q(lado))
                y.set(q("val"), "single" if bordas else "nil")
                if bordas:
                    for k, v in (("sz", "4"), ("space", "0"), ("color", "auto")):
                        y.set(q(k), v)
        grade = etree.SubElement(tbl, q("tblGrid"))
        for w in larg:
            etree.SubElement(grade, q("gridCol")).set(q("w"), str(w))
        for i in range(t.rows()):
            tr = etree.SubElement(tbl, q("tr"))
            linha = t.cellAt(i, 0)
            guardado = linha.format().property(P_LINHA) if linha.row() == i else None
            trpr = _parse(guardado.encode("utf-8")) if guardado else etree.Element(q("trPr"))
            cab = trpr.find(q("tblHeader"))
            if i < f.headerRowCount() and cab is None:
                etree.SubElement(trpr, q("tblHeader"))
            elif i >= f.headerRowCount() and cab is not None:
                trpr.remove(cab)
            if len(trpr):
                tr.append(trpr)
            c = 0
            while c < t.columns():
                cel = t.cellAt(i, c)
                tr.append(self._xml_celula(cel, i, larg, mudou, bordas is not None))
                c += cel.columnSpan()
        return tbl

    def _xml_celula(self, cel, i, larg, mudou, bordas):
        f, span = cel.format(), cel.columnSpan()
        xml = f.property(P_TC)
        tc = etree.Element(q("tc"))
        pr = _parse(xml.encode("utf-8")) if xml else etree.Element(q("tcPr"))
        if mudou or pr.find(q("tcW")) is None:
            _por(pr, "tcW", ORDEM_TC, w=sum(larg[cel.column():cel.column() + span]), type="dxa")
        for nome in ("gridSpan", "vMerge") + (("tcBorders",) if bordas else ()):
            x = pr.find(q(nome))
            if x is not None:
                pr.remove(x)
        if span > 1:
            _por(pr, "gridSpan", ORDEM_TC, val=span)
        if cel.rowSpan() > 1:
            _por(pr, "vMerge", ORDEM_TC, val="restart" if cel.row() == i else None)
        fundo = cor_fundo(f)
        if fundo != (f.property(P_FUNDO_ORIG) or None):
            x = _por(pr, "shd", ORDEM_TC, val="clear", color="auto", fill=fundo or "auto")
            for k in ("themeFill", "themeFillShade", "themeFillTint", "themeColor"):
                x.attrib.pop(q(k), None)
        tc.append(pr)
        if cel.row() == i:
            for x in self._novo_corpo(self.texto.findBlock(cel.firstPosition()), cel.lastPosition()):
                tc.append(x)
        else:
            etree.SubElement(tc, q("p"))
        return tc

    def rotulos(self):
        """{número do bloco: (rótulo, nível)} das listas, recalculado só quando o texto muda."""
        rev = self.texto.revision()
        if self._rotulos[0] != rev:
            itens, b = [], self.texto.begin()
            while b.isValid():
                x = listas.de(b.blockFormat())
                if x:
                    itens.append((b.blockNumber(), *x))
                b = b.next()
            self._rotulos = (rev, self.numeracao.rotulos(itens))
        return self._rotulos[1]

    def _numeros_usados(self):
        usados, b = set(), self.texto.begin()
        while b.isValid():
            x = listas.de(b.blockFormat())
            if x:
                usados.add(x[0])
            b = b.next()
        return usados

    def _datas(self):
        """Propriedades do arquivo com a data desta gravação e, em peça nova, a de criação."""
        dados = self.partes.get("docProps/core.xml")
        if not dados:
            return None
        raiz = _parse(dados)
        agora = datetime.now(timezone.utc)
        for nome, quando in (("modified", agora), ("created", self.nascido)):
            for el in raiz.iter("{http://purl.org/dc/terms/}" + nome):
                if quando:
                    el.text = quando.strftime("%Y-%m-%dT%H:%M:%SZ")
        return etree.tostring(raiz, xml_declaration=True, encoding="UTF-8", standalone=True)

    def gravar(self, destino):
        """Grava em arquivo temporário e só troca no fim, para nunca deixar um .docx pela metade."""
        destino = Path(destino)
        for f in list(self.corpo):
            if f is not self.sect:
                self.corpo.remove(f)
        for i, el in enumerate(self._novo_corpo()):
            self.corpo.insert(i, el)
        xml = etree.tostring(self.raiz, xml_declaration=True, encoding="UTF-8", standalone=True)
        trocas, saem = self._partes_imagens(xml)
        trocas["word/document.xml"] = xml
        datas = self._datas()
        if datas:
            trocas["docProps/core.xml"] = datas
        numeros = self.numeracao.gravar(self._numeros_usados())
        if numeros:
            trocas["word/numbering.xml"] = numeros
            if "word/numbering.xml" not in self.partes:
                self._declarar(trocas, "numbering", "numbering.xml")
        fd, tmp = tempfile.mkstemp(suffix=".tmp", dir=str(destino.parent))
        try:
            with os.fdopen(fd, "wb") as arq, zipfile.ZipFile(arq, "w", zipfile.ZIP_DEFLATED) as z:
                for info, dados in self.itens:
                    if info.filename not in saem:
                        z.writestr(info, trocas.pop(info.filename, dados), zipfile.ZIP_DEFLATED)
                for nome, dados in trocas.items():
                    z.writestr(nome, dados, zipfile.ZIP_DEFLATED)
            if os.name != "nt":
                os.chmod(tmp, destino.stat().st_mode & 0o777 if destino.exists() else 0o644)
            os.replace(tmp, destino)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise

    @staticmethod
    def _declarar(trocas, tipo, arquivo):
        """Registra uma parte nova no pacote do .docx."""
        rels, tipos = _parse(trocas["word/_rels/document.xml.rels"]), _parse(trocas["[Content_Types].xml"])
        etree.SubElement(rels, "{%s}Relationship" % etree.QName(rels).namespace, Id="rIdJE" + tipo,
                         Type=R + "/" + tipo, Target=arquivo)
        etree.SubElement(tipos, "{%s}Override" % etree.QName(tipos).namespace, PartName="/word/" + arquivo,
                         ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.%s+xml" % tipo)
        for nome, el in (("word/_rels/document.xml.rels", rels), ("[Content_Types].xml", tipos)):
            trocas[nome] = etree.tostring(el, xml_declaration=True, encoding="UTF-8", standalone=True)

    def salvar(self, destino):
        destino = Path(destino)
        if destino.exists() and self.confirmado != destino:
            copias = Path.home() / ".justieditor" / "copias"
            copias.mkdir(parents=True, exist_ok=True)
            copia = copias / ("%s_%s.docx" % (destino.stem, uuid.uuid4().hex[:6]))
            shutil.copy2(destino, copia)
            self.original = copia
        self.gravar(destino)
        self.confirmado = self.caminho = destino
        self._mtime = destino.stat().st_mtime_ns
        self.texto.setModified(False)

    def mudou_fora(self):
        """O arquivo no disco não é mais o que esta janela gravou por último?"""
        try:
            return self.caminho.stat().st_mtime_ns != self._mtime
        except OSError:
            return False
