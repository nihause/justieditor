# -*- coding: utf-8 -*-
"""Listas numeradas e com marcadores, no modelo do Word (numbering.xml).

O número não faz parte do texto: é calculado e desenhado ao lado do parágrafo, como no Word.
Assim ele acompanha inclusões, exclusões e mudanças de nível.
"""
from lxml import etree
from PySide6.QtGui import QTextFormat

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_U = int(QTextFormat.Property.UserProperty)
P_NUM, P_NIVEL = _U + 10, _U + 11       # numId e nível (0 a 8)
P_MARCA = _U + 12                       # distância do marcador até o texto, em pixels
P_ESPERADO = _U + 13                    # recuo que a própria lista já define, em twips

SIMBOLOS = {"\uf0b7": "•", "\uf0a7": "▪", "\uf0d8": "➢", "\uf0fc": "✓", "\uf076": "❖", "\uf0a8": "◆",
            "\uf06f": "○", "o": "○", "\uf02d": "-", "\uf0e8": "➔"}

# Modelos: (formato, texto, recuo do texto, espaço do marcador) por nível, em twips.
_R = ((567, 567), (1134, 567), (1701, 567))
TIPOS = {
    "numero": [("decimal", "%1."), ("lowerLetter", "%2)"), ("lowerRoman", "%3.")],
    "parentese": [("decimal", "%1)"), ("lowerLetter", "%2)"), ("lowerRoman", "%3)")],
    "letra": [("lowerLetter", "%1)"), ("decimal", "%2)"), ("lowerRoman", "%3)")],
    "romano": [("upperRoman", "%1."), ("lowerLetter", "%2)"), ("decimal", "%3)")],
    "multi": [("decimal", "%1."), ("decimal", "%1.%2."), ("decimal", "%1.%2.%3.")],
    "marcador": [("bullet", "•"), ("bullet", "○"), ("bullet", "▪")],
}
RECUOS = {"romano": ((709, 709), (1276, 567), (1843, 567)), "multi": ((567, 567), (1276, 709), (2127, 851))}


def q(n):
    return "{%s}%s" % (W, n)


def _v(el, nome="val", padrao=None):
    return el.get(q(nome), padrao) if el is not None else padrao


def _int(v, padrao=0):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return padrao


class Nivel:
    def __init__(self, fmt="decimal", texto="%1.", inicio=1, left=0, first=0, negrito=None, italico=None,
                 cor=None, direita=False, legal=False):
        self.fmt, self.texto, self.inicio, self.left, self.first = fmt, texto, inicio, left, first
        self.negrito, self.italico, self.cor, self.direita, self.legal = negrito, italico, cor, direita, legal


def romano(n):
    s = ""
    for v, r in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
                 (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= v:
            s, n = s + r, n - v
    return s


def escrever(n, fmt):
    if fmt in ("lowerLetter", "upperLetter"):
        s = chr(97 + (n - 1) % 26) * ((n - 1) // 26 + 1) if n > 0 else ""
        return s if fmt == "lowerLetter" else s.upper()
    if fmt in ("lowerRoman", "upperRoman"):
        return romano(n) if fmt == "upperRoman" else romano(n).lower()
    if fmt == "decimalZero":
        return "%02d" % n
    if fmt == "ordinal":
        return "%dº" % n
    return "" if fmt == "none" else str(n)


CONHECIDOS = {"decimal", "decimalZero", "lowerLetter", "upperLetter", "lowerRoman", "upperRoman", "bullet",
              "ordinal", "none"}


class Numeracao:
    def __init__(self, xml=None):
        self.xml = xml
        self.nums = {}          # numId -> (abstrato, [níveis], {nível: reinício})
        self.novas = {}         # numId -> (tipo, abstrato), criadas nesta sessão
        self.abstratos = {}
        if xml:
            raiz = etree.fromstring(xml, etree.XMLParser(resolve_entities=False, no_network=True))
            for a in raiz.findall(q("abstractNum")):
                self.abstratos[_int(_v(a, "abstractNumId"))] = self._niveis(a.findall(q("lvl")))
            for n in raiz.findall(q("num")):
                ab = _int(_v(n.find(q("abstractNumId"))), -1)
                niveis, reinicio = dict(self.abstratos.get(ab, {})), {}
                for o in n.findall(q("lvlOverride")):
                    i = _int(_v(o, "ilvl"))
                    if o.find(q("startOverride")) is not None:
                        reinicio[i] = _int(_v(o.find(q("startOverride"))), 1)
                    niveis.update(self._niveis(o.findall(q("lvl"))))
                self.nums[_int(_v(n, "numId"))] = (ab, niveis, reinicio)

    @staticmethod
    def _niveis(lvls):
        d = {}
        for l in lvls:
            ind, rpr = l.find("%s/%s" % (q("pPr"), q("ind"))), l.find(q("rPr"))
            n = Nivel(_v(l.find(q("numFmt")), padrao="decimal"), _v(l.find(q("lvlText")), padrao=""),
                      _int(_v(l.find(q("start"))), 1))
            if ind is not None:
                n.left = _int(_v(ind, "left", _v(ind, "start", 0)))
                n.first = -_int(_v(ind, "hanging")) if _v(ind, "hanging") else _int(_v(ind, "firstLine", 0))
            n.direita = _v(l.find(q("lvlJc"))) in ("right", "end")
            n.legal = l.find(q("isLgl")) is not None
            if rpr is not None:
                for nome, campo in (("b", "negrito"), ("i", "italico")):
                    if rpr.find(q(nome)) is not None:
                        setattr(n, campo, _v(rpr.find(q(nome)), padrao="1") not in ("0", "false"))
                n.cor = _v(rpr.find(q("color")))
            if n.fmt == "bullet":
                n.texto = SIMBOLOS.get(n.texto, n.texto if n.texto and n.texto < "\ue000" else "•")
            d[_int(_v(l, "ilvl"))] = n
        return d

    def nivel(self, num, i):
        return self.nums[num][1].get(i) if num in self.nums else None

    def criar(self, tipo):
        """Lista nova, contando do início."""
        num = max(self.nums, default=0) + 1
        ab = max(self.abstratos, default=-1) + 1
        niveis = {}
        for i in range(9):
            fmt, texto = TIPOS[tipo][i % 3]
            rec = RECUOS.get(tipo, _R)
            left, esp = rec[i] if i < 3 else (rec[2][0] + 567 * (i - 2), rec[2][1])
            if tipo == "multi":
                fmt, texto = "decimal", "".join("%%%d." % (k + 1) for k in range(i + 1))
            elif fmt != "bullet":
                texto = "%%%d" % (i + 1) + texto[2:]
            niveis[i] = Nivel(fmt, texto, 1, left, -esp)
        self.abstratos[ab] = niveis
        self.nums[num] = (ab, niveis, {})
        self.novas[num] = (tipo, ab)
        return num

    def tipo(self, num):
        """Nome do modelo mais parecido, para marcar o botão e para continuar uma lista."""
        if num in self.novas:
            return self.novas[num][0]
        n = self.nivel(num, 0)
        if n is None:
            return None
        if n.fmt == "bullet":
            return "marcador"
        seg = self.nivel(num, 1)
        if seg is not None and "%1" in seg.texto and "%2" in seg.texto:
            return "multi"
        for t, m in TIPOS.items():
            if (n.fmt, n.texto) == m[0]:
                return t
        return "numero"

    def rotulos(self, blocos):
        """{posição na sequência: (rótulo, Nivel)}. blocos = [(chave, numId, nível)] em ordem de leitura."""
        conta, vistos, saida = {}, set(), {}
        for chave, num, i in blocos:
            n = self.nivel(num, i)
            if n is None:
                continue
            ab, niveis, reinicio = self.nums[num]
            c = conta.setdefault(ab, {})
            if num not in vistos:
                vistos.add(num)
                for k, v in reinicio.items():
                    c[k] = v - 1
            for k in range(i):
                if k not in c:
                    c[k] = niveis[k].inicio if k in niveis else 1
            c[i] = c.get(i, n.inicio - 1) + 1
            for k in [k for k in c if k > i]:
                del c[k]
            t = n.texto
            if n.fmt != "bullet":
                for k in range(9):
                    marca = "%%%d" % (k + 1)
                    if marca in t:
                        fmt = niveis[k].fmt if k in niveis else "decimal"
                        t = t.replace(marca, escrever(c.get(k, 1), "decimal" if n.legal and fmt != "none" else fmt))
            saida[chave] = (t, n)
        return saida

    def gravar(self, usados):
        """numbering.xml com as listas novas que estão em uso, ou None se nada mudou."""
        novas = [(n, *self.novas[n]) for n in sorted(self.novas) if n in usados]
        if not novas:
            return None
        raiz = etree.fromstring(self.xml) if self.xml else etree.Element(q("numbering"), nsmap={"w": W})

        def sub(pai, nome, **at):
            e = etree.SubElement(pai, q(nome))
            for k, v in at.items():
                e.set(q(k), str(v))
            return e
        for num, tipo, ab in novas:
            a = etree.Element(q("abstractNum"))
            a.set(q("abstractNumId"), str(ab))
            sub(a, "multiLevelType", val="multilevel")
            for i, n in self.abstratos[ab].items():
                l = sub(a, "lvl", ilvl=i)
                sub(l, "start", val=1)
                sub(l, "numFmt", val=n.fmt)
                sub(l, "lvlText", val=n.texto)
                sub(l, "lvlJc", val="left")
                sub(sub(l, "pPr"), "ind", left=n.left, hanging=-n.first)
            nums = raiz.findall(q("num"))       # o esquema pede todos os abstractNum antes dos num
            if nums:
                nums[0].addprevious(a)
            else:
                fim = raiz.find(q("numIdMacAtCleanup"))
                raiz.append(a) if fim is None else fim.addprevious(a)
            e = etree.Element(q("num"))
            e.set(q("numId"), str(num))
            sub(e, "abstractNumId", val=ab)
            nums = raiz.findall(q("num"))
            (nums[-1] if nums else a).addnext(e)
        return etree.tostring(raiz, xml_declaration=True, encoding="UTF-8", standalone=True)


def aplicar(f, numeracao, num, nivel, px):
    """Põe a lista num QTextBlockFormat."""
    n = numeracao.nivel(num, nivel)
    f.setProperty(P_NUM, num)
    f.setProperty(P_NIVEL, nivel)
    f.setLeftMargin(px(n.left))
    f.setTextIndent(0 if n.first < 0 else px(n.first + 567))
    f.setProperty(P_MARCA, float(px(-n.first if n.first < 0 else 567)))
    f.setProperty(P_ESPERADO, n.left)
    return f


def tirar(f):
    for p in (P_NUM, P_NIVEL, P_MARCA, P_ESPERADO):
        f.clearProperty(p)
    f.setLeftMargin(0)
    f.setTextIndent(0)
    return f


def de(f):
    """(numId, nível) do parágrafo, ou None."""
    n = f.property(P_NUM)
    return (int(n), int(f.property(P_NIVEL) or 0)) if n else None
