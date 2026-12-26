# -*- coding: utf-8 -*-
"""Desenha o cabeçalho e o rodapé do .docx na folha, para a tela e para o PDF.

Só desenha: nada aqui muda o arquivo. O que não souber desenhar entra em `faltou`, e aí o PDF
continua saindo pelo Word ou pelo LibreOffice, para nunca faltar pedaço sem aviso.
"""
import copy
import posixpath
import re

from lxml import etree
from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (QAbstractTextDocumentLayout, QColor, QFont, QImage, QPagedPaintDevice, QPainter, QPalette, QPen, QTextCursor,
                           QTextDocument, QTextOption)

import documento as dx
import listas
from documento import A, PIC, R, WP, _local, _num, _parse, _val, px, q

MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
WPS = "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
WPG = "http://schemas.microsoft.com/office/word/2010/wordprocessingGroup"
V = "urn:schemas-microsoft-com:vml"
PAGINA, TOTAL = "\ue000", "\ue001"          # lugar do número da página e do total
SOLTAR = {"hyperlink", "smartTag", "ins", "customXml"}
SUMIR = {"del", "bookmarkStart", "bookmarkEnd", "commentRangeStart", "commentRangeEnd", "permStart", "permEnd",
         "proofErr", "commentReference", "moveFrom"}
TIPOS = ("default", "first", "even")
MEDIDA = {"pt": 20, "in": 1440, "cm": 567, "mm": 56.7, "pc": 240, "px": 15, "": 15}


def emu(v):
    return px(_num(v) / 635.0)


def medida(v):
    """'528.8pt' em pixels da tela."""
    m = re.fullmatch(r"\s*(-?[\d.]+)\s*([a-z]*)\s*", v or "")
    return px(float(m.group(1)) * MEDIDA.get(m.group(2), 20)) if m else 0.0


def fracao(v, padrao):
    try:
        return float(v[:-1]) / 65536 if v.endswith("f") else float(v)
    except (AttributeError, ValueError):
        return padrao


_menores = {}


def pintar(p, r, img):
    """Imagem grande na tela é reduzida com calma antes, senão o logotipo fica serrilhado. No PDF vai inteira."""
    m = p.worldTransform()
    larg, alt = round(r.width() * abs(m.m11())), round(r.height() * abs(m.m22()))
    if isinstance(p.device(), QPagedPaintDevice) or min(larg, alt) < 1 or img.width() < larg * 1.4:
        p.drawImage(r, img)
        return
    chave = img.cacheKey(), larg, alt
    if chave not in _menores:
        if len(_menores) > 24:
            _menores.clear()
        _menores[chave] = img.scaled(larg, alt, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    p.drawImage(r, _menores[chave])


def secoes(corpo):
    """Referências de cabeçalho e rodapé que valem na última seção. O que falta nela vem das anteriores."""
    achadas = {}
    for s in corpo.iter(q("sectPr")):
        for x in s:
            if _local(x) in ("headerReference", "footerReference"):
                achadas[_local(x), _val(x, "type", "default")] = x
    return achadas


def _trocar(el, novos):
    pai, i = el.getparent(), el.getparent().index(el)
    pai.remove(el)
    for k, x in enumerate(novos):
        pai.insert(i + k, x)


class _Trecho(dx.Documento):
    """Um pedaço de texto fora do corpo: cabeçalho, rodapé ou caixa de texto."""

    def __init__(self, timbre, raiz, rels, largura):        # não chama o de Documento: não há arquivo a abrir
        self.timbre, d = timbre, timbre.doc
        self.caminho, self.sect, self.corpo, self.rels = True, None, raiz, rels
        self.opacos, self.figuras, self.midias, self.limitacoes = {}, {}, {}, set()
        self.partes, self.estilos, self.numeracao = d.partes, d.estilos, d.numeracao
        self.base_tabela, self.tabela_antes, self._rotulos = ({}, {}), None, (None, {})
        self.desvio_tabela = d.desvio_tabela
        self.largura, self.altura = dx.tw(largura), 20000
        self.margens = dict.fromkeys(("top", "right", "bottom", "left"), 0)
        self.soltos, self.bordas, self.figs = [], [], []                   # (elemento, bloco); (bloco, {lado: (px, cor, folga)})
        t = self.texto = QTextDocument()
        t.setUndoRedoEnabled(False)
        t.setUseDesignMetrics(True)
        t.setDocumentMargin(0)
        fonte = QFont(dx.FONTE)
        fonte.setPointSize(dx.CORPO)
        t.setDefaultFont(fonte)
        opcao = t.defaultTextOption()
        opcao.setTabStopDistance(px(708))
        t.setDefaultTextOption(opcao)
        t.setTextWidth(largura)
        self._limpar()
        self._carregar()
        self._numerar()
        for x in self.limitacoes - {"borda ou fundo de parágrafo", "imagem com posição livre ou recorte"}:
            timbre.faltou.add(x)

    def _limpar(self):
        """Deixa só texto, tabela e desenho: abre os envoltórios e resolve os campos."""
        for ac in list(self.corpo.iter("{%s}AlternateContent" % MC)):
            if ac.getparent() is None:
                continue
            escolha = [c for c in ac.findall("{%s}Choice" % MC) if c.get("Requires") in ("wps", "wpg", "wpi", "wp14")]
            ramo = escolha[0] if escolha else ac.find("{%s}Fallback" % MC)
            _trocar(ac, list(ramo) if ramo is not None else [])
        for sdt in list(self.corpo.iter(q("sdt"))):
            c = sdt.find(q("sdtContent"))
            _trocar(sdt, list(c) if c is not None else [])
        for x in list(self.corpo.iter()):
            n = _local(x)
            if x.getparent() is None or not isinstance(x.tag, str) or etree.QName(x).namespace != dx.W:
                continue
            if n in SUMIR:
                x.getparent().remove(x)
            elif n in SOLTAR:
                _trocar(x, list(x))
            elif n == "fldSimple":
                marca = self._campo(_val(x, "instr", ""))
                filhos = list(x)
                if marca:
                    filhos = [self._marca(x.find(q("r")), marca)]
                _trocar(x, filhos)
        for p in list(self.corpo.iter(q("p"))):         # moldura vazia não ocupa lugar no Word
            if p.find("%s/%s" % (q("pPr"), q("framePr"))) is not None and p.find(q("r")) is None and p.getparent().tag != q("tc"):
                p.getparent().remove(p)
        for p in list(self.corpo.iter(q("p"))):
            fase, instr, marca = [], "", None               # fase: um item por campo aberto
            for r in list(p.iter(q("r"))):
                if next(r.iterancestors(q("p"))) is not p:  # dentro de uma caixa de texto
                    continue
                for f in list(r):
                    n = _local(f)
                    if n == "fldChar":
                        tipo = _val(f, "fldCharType")
                        if tipo == "begin":
                            fase.append("instr")
                            instr = ""
                        elif tipo == "separate" and fase:
                            fase[-1], marca = "valor", self._campo(instr)
                            if marca:
                                r.addprevious(self._marca(r, marca))
                        elif tipo == "end" and fase:
                            if fase.pop() == "instr" and self._campo(instr):
                                r.addprevious(self._marca(r, self._campo(instr)))
                            marca = None
                        r.remove(f)
                    elif n == "instrText":
                        instr += f.text or ""
                        r.remove(f)
                    elif n != "rPr" and fase and (fase[-1] == "instr" or marca):
                        r.remove(f)

    def _campo(self, instr):
        nome = (instr.split() or [""])[0].upper()
        if nome in ("PAGE", "NUMPAGES", "SECTIONPAGES"):
            formato = re.search(r"\\\*\s*(\w+)", instr.replace("MERGEFORMAT", ""), re.I)
            if formato and formato.group(1).lower() not in ("arabic", "charformat"):
                self.timbre.faltou.add("numeração especial")
            return PAGINA if nome == "PAGE" else TOTAL
        if nome and nome != "HYPERLINK":
            self.timbre.faltou.add("campo")
        return None

    @staticmethod
    def _marca(r, texto):
        novo = etree.Element(q("r"), nsmap={"w": dx.W})
        if r is not None and r.find(q("rPr")) is not None:
            novo.append(copy.deepcopy(r.find(q("rPr"))))
        etree.SubElement(novo, q("t")).text = texto
        return novo

    def _numerar(self):
        for marca, valor in ((PAGINA, self.timbre.pagina), (TOTAL, self.timbre.total)):
            c = self.texto.find(marca)
            while not c.isNull():
                self.timbre.numerado = True
                c.insertText(str(valor), c.charFormat())
                c = self.texto.find(marca, c)

    def _paragrafo(self, p, soltos):
        livres = []
        for d in list(p.iter(q("drawing"), q("pict"), q("object"))):
            if next(d.iterancestors(q("p"))) is not p:
                continue
            solto = d.find("{%s}anchor" % WP) is not None if _local(d) == "drawing" else \
                any("position:absolute" in (x.get("style") or "").replace(" ", "") for x in d)
            if solto:
                d.getparent().remove(d)
                livres.append(d)
        super()._paragrafo(p, [])
        bloco = self.cur.block()
        n = bloco.blockNumber()
        self.soltos += [(d, n) for d in livres]
        self._enfeites(p, bloco)

    def _enfeites(self, p, bloco):
        """Paradas de tabulação e bordas do parágrafo, do estilo e dele mesmo."""
        ppr = p.find(q("pPr"))
        sid = (_val(ppr.find(q("pStyle"))) if ppr is not None else None) or self.estilos.padrao_p
        cadeia, vistos = [ppr] if ppr is not None else [], set()
        while sid in self.estilos.por_id and sid not in vistos:
            vistos.add(sid)
            cadeia.append(self.estilos.por_id[sid].find(q("pPr")))
            sid = _val(self.estilos.por_id[sid].find(q("basedOn")))
        paradas, bordas = {}, {}
        for pr in reversed([x for x in cadeia if x is not None]):
            for t in pr.findall("%s/%s" % (q("tabs"), q("tab"))):
                pos = _num(_val(t, "pos"))
                if _val(t) == "clear":
                    paradas.pop(pos, None)
                else:
                    paradas[pos] = _val(t)
                    if _val(t, "leader", "none") != "none":
                        self.timbre.faltou.add("tabulação com pontilhado")
            bd = pr.find(q("pBdr"))
            for b in bd if bd is not None else ():
                bordas[_local(b)] = b
            sombra = pr.find(q("shd"))
            if pr.find(q("framePr")) is not None or (sombra is not None and _val(sombra, "fill", "auto") != "auto"):
                self.timbre.faltou.add("borda ou fundo de parágrafo")
        if paradas:
            tipos = {"center": QTextOption.TabType.CenterTab, "right": QTextOption.TabType.RightTab,
                     "end": QTextOption.TabType.RightTab, "decimal": QTextOption.TabType.DelimiterTab}
            f = bloco.blockFormat()
            f.setTabPositions([QTextOption.Tab(px(k), tipos.get(v, QTextOption.TabType.LeftTab), ",")
                               for k, v in sorted(paradas.items())])
            QTextCursor(bloco).setBlockFormat(f)
        riscos = {}
        for lado, b in bordas.items():
            if lado in ("top", "bottom", "left", "right") and _val(b) not in ("nil", "none"):
                if _val(b) not in ("single", "thick"):
                    self.timbre.faltou.add("borda ou fundo de parágrafo")
                cor = _val(b, "color", "auto")
                riscos[lado] = (px(_num(_val(b, "sz"), 4) * 2.5), QColor("black" if cor == "auto" else "#" + cor),
                                px(_num(_val(b, "space")) * 20))
        if riscos:
            self.bordas.append((bloco.blockNumber(), riscos))
        if bloco.blockFormat().property(listas.P_NUM):
            self.timbre.faltou.add("lista no cabeçalho")

    def _tabela(self, tbl, soltos):
        if not super()._tabela(tbl, soltos):
            return False
        t, jc = self.tabela_antes, tbl.find("%s/%s" % (q("tblPr"), q("jc")))
        f = t.format()
        sobra = self.texto.textWidth() - px(sum(dx.larguras(t)))
        if _val(jc) in ("center", "right", "end") and sobra < 0:    # mais larga que o texto: passa dos dois lados
            f.setAlignment(Qt.AlignmentFlag.AlignLeft)
            f.setLeftMargin(sobra / 2 if _val(jc) == "center" else sobra)
            t.setFormat(f)
        return True

    def _inserir(self, el, img, larg, alt, bloco):
        """No texto vai só o lugar da imagem. Quem pinta é escrever(), com a redução bem feita."""
        vazio = QImage(1, 1, QImage.Format.Format_ARGB32)
        vazio.fill(0)
        super()._inserir(el, vazio, larg, alt, bloco)
        c = QTextCursor(self.cur)
        c.setPosition(self.cur.position() - 1)
        c.setKeepPositionOnInsert(True)
        self.figs.append((c, img, larg, alt))

    def _opaco(self, el, rotulo, bloco=False):
        """No timbre não há caixa cinza. Imagem de VML em linha ainda dá para mostrar."""
        for x in el if isinstance(el, list) else [el]:
            for forma in x.iter("{%s}shape" % V, "{%s}rect" % V):
                est = estilo_vml(forma)
                img = self.timbre.imagem_vml(forma, self.rels)
                if img is not None:
                    self._inserir(x, img, medida(est.get("width")), medida(est.get("height")), False)
                    return
        if rotulo:
            self.timbre.faltou.add(rotulo)

    def _imagem(self, desenho, run):
        dentro = desenho.find("{%s}inline" % WP)
        pic = desenho.find(".//{%s}pic" % PIC)
        img = self.timbre.imagem_pic(pic, self.rels) if pic is not None else None
        if img is None or dentro is None:
            return False
        ext = dentro.find("{%s}extent" % WP)
        self._inserir(run, img, emu(ext.get("cx")), emu(ext.get("cy")), False)
        return True


def estilo_vml(forma):
    return dict((a.strip(), b.strip()) for a, b in
                (x.split(":", 1) for x in (forma.get("style") or "").split(";") if ":" in x))


class _Quadro:
    """Um cabeçalho ou rodapé pronto para desenhar numa página."""

    def __init__(self, timbre, qual, parte):
        self.t, d = timbre, timbre.doc
        self.rodape = qual == "footerReference"
        self.atras, self.frente = [], []            # [(ordem, função que desenha)]
        rels = timbre.rels_de(parte)
        self.x = px(d.margens["left"])
        largura = px(d.largura - d.margens["left"] - d.margens["right"])
        self.trecho = tr = _Trecho(timbre, _parse(d.partes[parte]), rels, largura)
        lay = tr.texto.documentLayout()
        # Quem fica solto e afasta o texto muda o lugar dos parágrafos, então vai um de cada vez.
        prontos = []
        for el, n in tr.soltos:
            topo = lay.blockBoundingRect(tr.texto.findBlockByNumber(n)).top()
            prontos.append((el, n, topo))
            if not self.rodape:
                self._afastar(el, n, topo)
        self.altura = lay.documentSize().height()
        self.y = px(d.altura) - px(timbre.dist["footer"]) - self.altura if self.rodape else px(timbre.dist["header"])
        self.fim = self.altura
        for el, n, topo in prontos:
            r = lay.blockBoundingRect(tr.texto.findBlockByNumber(n))
            if self.rodape:
                topo = r.top()
            self._solto(el, rels, self.y + topo)

    def _caixa(self, a, y):
        """Retângulo de um wp:anchor na folha."""
        d, m = self.t.doc, self.t.margens
        ext = a.find("{%s}extent" % WP)
        larg, alt = emu(ext.get("cx")), emu(ext.get("cy"))
        lf, af = px(d.largura), px(d.altura)
        e, dr, c, b = (px(m[k]) for k in ("left", "right", "top", "bottom"))
        saida = []
        for eixo, tam in (("H", larg), ("V", alt)):
            pos = a.find("{%s}position%s" % (WP, eixo))
            de = pos.get("relativeFrom") if pos is not None else "page"
            areas = ({"page": (0, lf), "leftMargin": (0, e), "insideMargin": (0, e), "rightMargin": (lf - dr, dr),
                      "outsideMargin": (lf - dr, dr)} if eixo == "H" else
                     {"page": (0, af), "margin": (c, af - c - b), "topMargin": (0, c), "bottomMargin": (af - b, b),
                      "insideMargin": (0, c), "outsideMargin": (af - b, b)})
            ini, tamanho = areas.get(de, (e, lf - e - dr) if eixo == "H" else (y, 0))
            al = pos.find("{%s}align" % WP) if pos is not None else None
            off = pos.find("{%s}posOffset" % WP) if pos is not None else None
            if al is not None:
                k = {"center": 0.5, "right": 1, "bottom": 1, "outside": 1}.get(al.text, 0)
                saida.append(ini + (tamanho - tam) * k)
            elif off is not None:
                saida.append(ini + emu(off.text))
            else:
                self.t.faltou.add("desenho")
                saida.append(ini)
        return QRectF(saida[0], saida[1], larg, alt)

    def _afastar(self, el, n, topo):
        """Texto do cabeçalho ao lado ou abaixo de uma imagem que não deixa o texto passar por cima."""
        a = el.find("{%s}anchor" % WP)
        if a is None:
            return
        volta = next((_local(x) for x in a if _local(x).startswith("wrap")), "wrapNone")
        if volta == "wrapNone" or a.get("behindDoc") in ("1", "true"):
            return
        r = self._caixa(a, px(self.t.dist["header"]) + topo).translated(-self.x, -px(self.t.dist["header"]))
        util, minimo = self.trecho.texto.textWidth(), px(1440)
        esq, dirt = r.left(), util - r.right()
        lay = self.trecho.texto.documentLayout()
        for i in range(self.trecho.texto.blockCount()):
            b = self.trecho.texto.findBlockByNumber(i)
            br = lay.blockBoundingRect(b)
            if br.top() >= r.bottom() - 1 or br.bottom() <= r.top() + 1:
                continue
            f = b.blockFormat()
            if volta == "wrapTopAndBottom" or max(esq, dirt) < minimo:
                f.setTopMargin(f.topMargin() + r.bottom() - br.top())
            elif dirt >= esq:
                f.setLeftMargin(max(f.leftMargin(), r.right() + px(_num(a.get("distR")) / 635)))
            else:
                f.setRightMargin(max(f.rightMargin(), util - r.left() + px(_num(a.get("distL")) / 635)))
            QTextCursor(b).setBlockFormat(f)

    def _por(self, ordem, atras, f):
        (self.atras if atras else self.frente).append((ordem, f))

    def _solto(self, el, rels, y):
        a = el.find("{%s}anchor" % WP)
        if a is not None:
            r = self._caixa(a, y)
            dado = a.find(".//{%s}graphicData" % A)
            atras, ordem = a.get("behindDoc") in ("1", "true"), _num(a.get("relativeHeight"))
            for x in dado if dado is not None else ():
                self._forma(x, r, rels, ordem, atras)
            return
        for f in el:
            if etree.QName(f).namespace != V or _local(f) == "shapetype":
                continue
            est = estilo_vml(f)
            img = self.t.imagem_vml(f, rels)
            if img is None or _num(est.get("rotation")):
                self.t.faltou.add("desenho")
                continue
            d, m = self.t.doc, self.t.margens
            larg, alt = medida(est.get("width")), medida(est.get("height"))
            e, dr, c, b = (px(m[k]) for k in ("left", "right", "top", "bottom"))
            ph, pv = "mso-position-horizontal", "mso-position-vertical"
            xi, xl = (0, px(d.largura)) if est.get(ph + "-relative") == "page" else (e, px(d.largura) - e - dr)
            yi, yl = {"page": (0, px(d.altura)), "margin": (c, px(d.altura) - c - b)}.get(est.get(pv + "-relative"), (y, 0))
            kx = {"left": 0, "center": 0.5, "right": 1}.get(est.get(ph))
            ky = {"top": 0, "center": 0.5, "bottom": 1}.get(est.get(pv))
            x = xi + (xl - larg) * kx if kx is not None else xi + medida(est.get("margin-left")) + medida(est.get("left"))
            yy = yi + (yl - alt) * ky if ky is not None else yi + medida(est.get("margin-top")) + medida(est.get("top"))
            z = _num(est.get("z-index"))
            self._por(z, z < 0, lambda p, r=QRectF(x, yy, larg, alt), i=img: pintar(p, r, i))

    def _forma(self, x, r, rels, ordem, atras):
        n = _local(x)
        if n in ("wgp", "grpSp"):
            xf = x.find("*/{%s}xfrm" % A)
            co, ce = (xf.find("{%s}%s" % (A, k)) if xf is not None else None for k in ("chOff", "chExt"))
            if co is None or _num(xf.get("rot")) or not _num(ce.get("cx")) or not _num(ce.get("cy")):
                self.t.faltou.add("desenho")
                return
            kx, ky = r.width() / _num(ce.get("cx")), r.height() / _num(ce.get("cy"))
            for f in x:
                fx = f.find("*/{%s}xfrm" % A) if _local(f) in ("pic", "wsp", "grpSp") else None
                if fx is not None:
                    o, e = fx.find("{%s}off" % A), fx.find("{%s}ext" % A)
                    self._forma(f, QRectF(r.x() + (_num(o.get("x")) - _num(co.get("x"))) * kx,
                                          r.y() + (_num(o.get("y")) - _num(co.get("y"))) * ky,
                                          _num(e.get("cx")) * kx, _num(e.get("cy")) * ky), rels, ordem, atras)
            return
        sp = x.find("{%s}spPr" % (PIC if n == "pic" else WPS))
        xf = sp.find("{%s}xfrm" % A) if sp is not None else None
        giro = xf is not None and any(xf.get(k) not in (None, "0", "false") for k in ("rot", "flipH", "flipV"))
        if n == "pic":
            img = self.t.imagem_pic(x, rels)
            if img is None or giro:
                self.t.faltou.add("desenho")
            if img is not None:
                self._por(ordem, atras, lambda p: pintar(p, r, img))
            return
        if n != "wsp" or sp is None:
            self.t.faltou.add("desenho")
            return
        geo = sp.find("{%s}prstGeom" % A)
        tipo = geo.get("prst") if geo is not None else ""
        risca = tipo in ("line", "straightConnector1")
        if tipo not in ("line", "straightConnector1", "rect", "roundRect", "ellipse") or (giro and not (risca and min(r.width(), r.height()) < 2)):
            self.t.faltou.add("desenho")
            return
        ln, est = sp.find("{%s}ln" % A), x.find("{%s}style" % WPS)
        fundo, traco = self.t.cor(sp), self.t.cor(ln) if ln is not None else None
        if est is not None:                             # sem cor própria vale a do estilo da forma
            if fundo is None and sp.find("{%s}noFill" % A) is None and _num(est.find("{%s}fillRef" % A).get("idx")):
                fundo = self.t.cor(est.find("{%s}fillRef" % A), True)
            if traco is None and (ln is None or ln.find("{%s}noFill" % A) is None) and _num(est.find("{%s}lnRef" % A).get("idx")):
                traco = self.t.cor(est.find("{%s}lnRef" % A), True)
        grosso = emu(ln.get("w", 9525)) if ln is not None else emu(9525)

        def f(p):
            p.save()
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(traco, grosso, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap) if traco else Qt.PenStyle.NoPen)
            p.setBrush(fundo if fundo and not risca else Qt.BrushStyle.NoBrush)
            if risca:
                p.drawLine(r.topLeft(), r.bottomRight())
            elif tipo == "ellipse":
                p.drawEllipse(r)
            elif tipo == "roundRect":
                raio = min(r.width(), r.height()) / 6
                p.drawRoundedRect(r, raio, raio)
            else:
                p.drawRect(r)
            p.restore()
        self._por(ordem, atras, f)
        cx = x.find("{%s}txbx/%s" % (WPS, q("txbxContent")))
        if cx is None:
            return
        bp = x.find("{%s}bodyPr" % WPS)
        esq, cima, dirt, baixo = (emu(bp.get(k, v)) for k, v in (("lIns", 91440), ("tIns", 45720), ("rIns", 91440), ("bIns", 45720)))
        if bp.get("vert", "horz") != "horz":
            self.t.faltou.add("desenho")
        raiz = etree.Element(q("hdr"))
        for f2 in copy.deepcopy(cx):
            raiz.append(f2)
        tr = _Trecho(self.t, raiz, rels, max(1.0, r.width() - esq - dirt))
        if tr.soltos:
            self.t.faltou.add("desenho")
        sobra = r.height() - cima - baixo - tr.texto.size().height()
        k = {"ctr": 0.5, "b": 1}.get(bp.get("anchor"), 0)
        self._por(ordem, atras, lambda p: escrever(p, tr, r.x() + esq, r.y() + cima + max(0, sobra) * k))

    def desenhar(self, p):
        for _, f in sorted(self.atras, key=lambda x: x[0]):
            f(p)
        escrever(p, self.trecho, self.x, self.y)
        for _, f in sorted(self.frente, key=lambda x: x[0]):
            f(p)


def escrever(p, trecho, x, y):
    lay = trecho.texto.documentLayout()
    ctx = QAbstractTextDocumentLayout.PaintContext()
    ctx.palette.setColor(QPalette.ColorRole.Text, QColor("black"))
    p.save()
    p.translate(x, y)
    lay.draw(p, ctx)
    for c, img, larg, alt in trecho.figs:
        b = c.block()
        linha, r = b.layout().lineForTextPosition(c.positionInBlock()), lay.blockBoundingRect(b)
        if linha.isValid():
            cx = linha.cursorToX(c.positionInBlock())
            cx = cx[0] if isinstance(cx, tuple) else cx
            pintar(p, QRectF(r.x() + cx, r.y() + linha.y() + linha.ascent() - alt, larg, alt), img)
    for n, lados in trecho.bordas:
        b = trecho.texto.findBlockByNumber(n)
        f, r = b.blockFormat(), lay.blockBoundingRect(b)
        r = QRectF(QPointF(f.leftMargin(), r.top()), QPointF(trecho.texto.textWidth() - f.rightMargin(), r.bottom()))
        for lado, (grosso, cor, folga) in lados.items():
            p.setPen(QPen(cor, grosso))
            k = folga + grosso / 2
            a, c = {"top": (r.topLeft() - QPointF(0, k), r.topRight() - QPointF(0, k)),
                    "bottom": (r.bottomLeft() + QPointF(0, k), r.bottomRight() + QPointF(0, k)),
                    "left": (r.topLeft() - QPointF(k, 0), r.bottomLeft() - QPointF(k, 0)),
                    "right": (r.topRight() + QPointF(k, 0), r.bottomRight() + QPointF(k, 0))}[lado]
            p.drawLine(a, c)
    p.restore()


class Timbre:
    def __init__(self, doc):
        self.doc, self.faltou, self.imagens, self.prontos = doc, set(), {}, {}
        self.margens = dict(doc.margens)
        self.pagina, self.total, self.numerado = 1, 1, False
        sect = doc.sect
        mar = sect.find(q("pgMar")) if sect is not None else None
        self.dist = {k: _num(_val(mar, k), 709) for k in ("header", "footer")}
        num = sect.find(q("pgNumType")) if sect is not None else None
        self.inicio = _num(_val(num, "start"), 1)
        if _val(num, "fmt", "decimal") != "decimal":
            self.faltou.add("numeração especial")
        self.primeira = sect is not None and sect.find(q("titlePg")) is not None and dx._ligado(sect.find(q("titlePg")))
        self.pares = b"<w:evenAndOddHeaders" in doc.partes.get("word/settings.xml", b"")
        self.partes = {}
        for (qual, tipo), x in secoes(doc.corpo).items():
            parte = posixpath.normpath("word/" + doc.rels.get(x.get("{%s}id" % R), "")) if not doc.rels.get(
                x.get("{%s}id" % R), "").startswith("/") else doc.rels[x.get("{%s}id" % R)][1:]
            if parte in doc.partes and (tipo == "default" or (tipo == "first" and self.primeira)
                                        or (tipo == "even" and self.pares)):
                self.partes[qual, tipo] = parte
        # Cabeçalho ou rodapé alto empurra o texto, como no Word. Margem negativa no arquivo é fixa.
        medidas = {}
        usados = ["default"] + ["first"] * self.primeira + ["even"] * self.pares
        for tipo in usados:
            c, r = self._quadro("headerReference", tipo), self._quadro("footerReference", tipo)
            medidas[tipo] = (max(self.margens["top"], self.dist["header"] + (dx.tw(c.altura) if c else 0)),
                             max(self.margens["bottom"], self.dist["footer"] + (dx.tw(r.altura) if r else 0)))
        if len(set(medidas.values())) > 1:
            self.faltou.add("cabeçalho ou rodapé de alturas diferentes")
        self.topo, self.base = (max(m[i] for m in medidas.values()) for i in (0, 1))
        for i, lado in enumerate(("top", "bottom")):
            if _num(_val(mar, lado)) < 0:
                if i:
                    self.base = self.margens["bottom"]
                else:
                    self.topo = self.margens["top"]
        self.margens.update(top=self.topo, bottom=self.base)    # marca d'água centraliza no que sobrou da folha
        self.prontos.clear()

    def _quadro(self, qual, tipo):
        parte = self.partes.get((qual, tipo))
        if parte is None:
            return None
        chave = (qual, tipo, self.pagina, self.total)
        achado = self.prontos.get(chave) or self.prontos.get((qual, tipo))
        if achado is None:
            self.numerado = False
            achado = _Quadro(self, qual, parte)
            if len(self.prontos) > 60:
                self.prontos.clear()
            self.prontos[chave if self.numerado else (qual, tipo)] = achado
        return achado

    def desenhar(self, p, pagina, total):
        self.pagina, self.total = pagina + self.inicio - 1, total
        tipo = "first" if self.primeira and pagina == 1 else "even" if self.pares and self.pagina % 2 == 0 else "default"
        p.save()
        p.setClipRect(QRectF(0, 0, px(self.doc.largura), px(self.doc.altura)), Qt.ClipOperation.IntersectClip)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for qual in ("headerReference", "footerReference"):
            x = self._quadro(qual, tipo)
            if x:
                x.desenhar(p)
        p.restore()

    # ---- imagens e cores
    def rels_de(self, parte):
        nome = posixpath.join(posixpath.dirname(parte), "_rels", posixpath.basename(parte) + ".rels")
        if nome not in self.doc.partes:
            return {}
        return {r.get("Id"): r.get("Target", "") for r in _parse(self.doc.partes[nome]) if r.get("TargetMode") != "External"}

    def _abrir(self, alvo, corte, clarear, opaco):
        chave = (alvo, corte, clarear, opaco)
        if chave in self.imagens:
            return self.imagens[chave]
        nome = alvo[1:] if alvo.startswith("/") else posixpath.normpath("word/" + alvo)
        img = QImage.fromData(self.doc.partes.get(nome, b""))
        if img.isNull():
            self.imagens[chave] = None
            return None
        if any(corte):
            e, c, d, b = corte
            l, a = img.width(), img.height()
            img = img.copy(QRect(round(l * e), round(a * c), max(1, round(l * (1 - e - d))), max(1, round(a * (1 - c - b)))))
        g, k = clarear                              # cor nova = g * cor + k, com a transparência mantida
        if (g, k) != (1, 0) or opaco < 1:
            if not 0 <= g < 1 or not 0 <= k <= 1 - g + 0.01:
                if (g, k) != (1, 0):
                    self.faltou.add("efeito de imagem")
                g, k = 1, 0
            novo = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
            p = QPainter(novo)
            if g < 1:
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
                p.fillRect(novo.rect(), QColor.fromRgbF(*[min(1.0, k / (1 - g))] * 3, 1 - g))
            if opaco < 1:
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
                p.fillRect(novo.rect(), QColor.fromRgbF(0, 0, 0, opaco))
            p.end()
            img = novo
        self.imagens[chave] = img
        return img

    def imagem_pic(self, pic, rels):
        blip = pic.find("{%s}blipFill/{%s}blip" % (PIC, A))
        alvo = rels.get(blip.get("{%s}embed" % R), "") if blip is not None else ""
        if not alvo:
            return None
        s = pic.find("{%s}blipFill/{%s}srcRect" % (PIC, A))
        corte = tuple(_num(s.get(k)) / 100000 if s is not None else 0 for k in "ltrb")
        clarear, opaco = (1, 0), 1.0
        for x in blip:
            n = _local(x)
            if n == "lum":
                g = 1 + _num(x.get("contrast")) / 100000
                clarear = (g, 0.5 - 0.5 * g + _num(x.get("bright")) / 200000)
            elif n == "alphaModFix":
                opaco = _num(x.get("amt"), 100000) / 100000
            elif n and n != "extLst":
                self.faltou.add("efeito de imagem")
        return self._abrir(alvo, corte, clarear, opaco)

    def imagem_vml(self, forma, rels):
        d = forma.find("{%s}imagedata" % V)
        alvo = rels.get(d.get("{%s}id" % R), "") if d is not None else ""
        if not alvo:
            return None
        corte = tuple(fracao(d.get("crop" + k), 0) for k in ("left", "top", "right", "bottom"))
        g, b = fracao(d.get("gain"), 1), fracao(d.get("blacklevel"), 0)
        return self._abrir(alvo, corte, (g, 0.5 - 0.5 * g + b) if (g, b) != (1, 0) else (1, 0), 1.0)

    def cor(self, el, direto=False):
        """Cor de um solidFill, ou None. direto: o próprio elemento traz a cor."""
        base = el if direto else el.find("{%s}solidFill" % A)
        if base is None:
            if any(_local(x) in ("gradFill", "blipFill", "pattFill") for x in el):
                self.faltou.add("desenho")
            return None
        for x in base:
            if _local(x) == "srgbClr":
                c = QColor("#" + x.get("val"))
            elif _local(x) == "sysClr":
                c = QColor("#" + x.get("lastClr", "000000"))
            elif _local(x) == "schemeClr":
                nome = {"tx1": "dk1", "bg1": "lt1", "tx2": "dk2", "bg2": "lt2"}.get(x.get("val"), x.get("val"))
                tema = self.doc.partes.get("word/theme/theme1.xml")
                achado = _parse(tema).find(".//{%s}clrScheme/{%s}%s" % (A, A, nome)) if tema else None
                c = self.cor(achado, True) if achado is not None else QColor("black")
            else:
                self.faltou.add("desenho")
                return QColor("black")
            for m in x:
                v, n = _num(m.get("val")) / 100000, _local(m)
                if n in ("lumMod", "lumOff"):
                    h, s, l, a = c.getHslF()
                    c = QColor.fromHslF(max(0.0, h), s, min(1.0, l * v if n == "lumMod" else l + v), a)
                elif n == "alpha":
                    c.setAlphaF(v)
                elif n in ("shade", "tint"):
                    k = 0 if n == "shade" else 1
                    c = QColor.fromRgbF(*(min(1.0, y * v + k * (1 - v)) for y in (c.redF(), c.greenF(), c.blueF())), c.alphaF())
            return c
        return None
