# -*- coding: utf-8 -*-
"""Corretor ortográfico em português: sublinha o que não conhece e sugere correções."""
import gc
import itertools
import re
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat

PASTA = Path(__file__).resolve().parent / "dicionario"
PESSOAL = Path.home() / ".justieditor" / "palavras.txt"

PALAVRA = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*")
ENDERECO = re.compile(r"\S+@\S+|https?://\S+|www\.\S+")
CLITICOS = set("me te se lhe lhes nos vos o a os as lo la los las no na nas á ás ão ei emos ia iam mo ma".split())
LETRAS = "aáàãâbcçdeéêfghiíjklmnoóõôpqrstuúvwxyz"
ACENTOS = {"a": "aáãâà", "e": "eéê", "i": "ií", "o": "oóõô", "u": "uú", "c": "cç"}
# Trocas de grafia comuns em português, testadas junto com os acentos.
TROCAS = [("ss", "ç"), ("ç", "ss"), ("s", "z"), ("z", "s"), ("x", "ch"), ("ch", "x"), ("s", "ss"), ("ss", "s"),
          ("j", "g"), ("g", "j"), ("c", "ss"), ("s", "c"), ("ss", "c"), ("c", "sc"), ("s", "x"), ("z", "x"),
          ("ss", "sc"), ("ç", "s"), ("s", "ç"), ("n", "m"), ("m", "n"), ("l", "u"), ("u", "l"), ("r", "rr"),
          ("rr", "r"), ("am", "ão"), ("", "h"), ("h", ""), ("i", "e"), ("e", "i"), ("o", "u"), ("u", "o"),
          ("ecess", "exce"), ("cess", "ce")]

COMUNS = {"concerteza": "com certeza", "derrepente": "de repente", "apartir": "a partir", "porisso": "por isso",
          "encima": "em cima", "prosseço": "processo", "atravéz": "através",
          "excessão": "exceção", "excessao": "exceção", "ancioso": "ansioso"}


def _sem_acento(p):
    for limpa, todas in ACENTOS.items():
        for x in todas[1:]:
            p = p.replace(x, limpa)
    return p


def _acentuar(p):
    """Todas as formas da palavra com até três letras acentuadas a mais ou a menos."""
    p = _sem_acento(p)
    onde = [i for i, l in enumerate(p) if l in ACENTOS]
    for n in range(0, 3):
        for posicoes in itertools.combinations(onde, n):
            for novas in itertools.product(*(ACENTOS[p[i]][1:] for i in posicoes)):
                q = list(p)
                for i, l in zip(posicoes, novas):
                    q[i] = l
                yield "".join(q)


class Dicionario(QObject):
    """Dicionário VERO mais as palavras do usuário. A carga roda em segundo plano."""

    def __init__(self):
        super().__init__()
        self.hunspell, self.erro = None, None
        self.cache = {}
        self.extras = set()
        for arq in (PASTA / "extras.txt", PESSOAL):
            try:
                for l in arq.read_text(encoding="utf-8").splitlines():
                    if l.strip() and not l.startswith("#"):
                        self.extras.add(l.strip().lower())
            except OSError:
                pass
        # O coletor de lixo do Python não pode rodar na linha paralela: ele destruiria objetos
        # da tela fora da linha principal e o programa cairia. Fica desligado só durante a carga.
        gc.disable()
        self.linha = threading.Thread(target=self._carregar, daemon=True)
        self.linha.start()
        self.vigia = QTimer(self)
        self.vigia.timeout.connect(self._terminou)
        self.vigia.start(100)

    def _terminou(self):
        if not self.linha.is_alive():
            self.vigia.stop()
            gc.freeze()                             # o dicionário é fixo, não precisa ser revisto
            gc.enable()

    def _carregar(self):
        try:
            from spylls.hunspell import Dictionary
            self.hunspell = Dictionary.from_files(str(PASTA / "pt_BR"))
        except Exception as e:                      # sem corretor o editor continua útil
            self.erro = str(e)

    def conhece(self, p):
        """True, False ou None quando a palavra ainda não foi consultada."""
        return True if p.lower() in self.extras else self.cache.get(p)

    def consultar(self, p):
        r = self.conhece(p)
        if r is None:
            r = self.cache[p] = self._existe(p)
        return r

    def _existe(self, p):
        p = p.replace("’", "'")
        if self.hunspell.lookup(p):
            return True
        if "-" in p:                                # dá-se-lhe, autor-réu, pagar-lhe-á
            partes = p.split("-")
            return all(x.lower() in CLITICOS or x.lower() in self.extras or self.hunspell.lookup(x)
                       for x in partes)
        return False

    def adicionar(self, p):
        self.extras.add(p.lower())
        PESSOAL.parent.mkdir(parents=True, exist_ok=True)
        with open(PESSOAL, "a", encoding="utf-8") as f:
            f.write(p + "\n")

    def sugerir(self, palavra, limite=6, prazo=0.6):
        p = palavra.lower()

        def candidatos():
            if p in COMUNS:
                yield COMUNS[p]
            yield from _acentuar(p)
            for a, b in TROCAS:
                for i in range(len(p) + 1):
                    if p.startswith(a, i):
                        yield p[:i] + b + p[i + len(a):]
            for i in range(len(p) - 1):
                yield p[:i] + p[i + 1] + p[i] + p[i + 2:]
            for i in range(len(p)):
                yield p[:i] + p[i + 1:]
            for a, b in TROCAS[:16]:                # troca de grafia e acento ao mesmo tempo
                for i in range(len(p) + 1):
                    if p.startswith(a, i):
                        yield from _acentuar(p[:i] + b.replace("ç", "c") + p[i + len(a):])
            for i in range(len(p) + 1):
                for l in LETRAS:
                    yield p[:i] + l + p[i:]
                    if i < len(p):
                        yield p[:i] + l + p[i + 1:]
            if not bons:
                for i in range(2, len(p) - 1):      # duas palavras grudadas
                    yield p[:i] + " " + p[i:]
        fim, vistos, bons = time.monotonic() + prazo, {p}, []
        for c in candidatos():
            if len(bons) >= limite or time.monotonic() > fim:
                break
            if c in vistos or not c:
                continue
            vistos.add(c)
            if all(self.hunspell.lookup(x) for x in c.split(" ")):
                bons.append(c)
        if palavra.isupper() and len(palavra) > 1:
            return [b.upper() for b in bons]
        return [b[0].upper() + b[1:] for b in bons] if palavra[0].isupper() else bons


def palavras(texto):
    """(início, palavra) do que vale a pena conferir."""
    fora = [m.span() for m in ENDERECO.finditer(texto)]
    for m in PALAVRA.finditer(texto):
        a, b = m.span()
        p = m.group()
        if len(p) < 2 or any(x <= a < y for x, y in fora):
            continue
        if p.isupper() and len(p) <= 5:             # sigla
            continue
        if (a and texto[a - 1].isdigit()) or texto[b:b + 1].isdigit():
            continue
        yield a, p


class Realce(QSyntaxHighlighter):
    """Sublinha os erros. Só enfeita a tela: não entra no .docx nem conta como alteração."""

    def __init__(self, dic, cursor):
        super().__init__(None)
        self.dic, self.cursor = dic, cursor
        self.ligado = True
        self.fila, self.esperando = [], {}
        self.adiada = None                          # palavra ainda sendo digitada
        self.f = QTextCharFormat()
        self.f.setUnderlineStyle(QTextCharFormat.UnderlineStyle.SpellCheckUnderline)
        self.f.setUnderlineColor(QColor("#d0021b"))
        self.relogio = QTimer(self)
        self.relogio.timeout.connect(self._trabalhar)

    def usar(self, doc):
        self.fila, self.esperando, self.adiada = [], {}, None
        self.setDocument(doc if self.ligado else None)

    def highlightBlock(self, texto):
        bloco = self.currentBlock()
        c = self.cursor()
        pos = c.position() - bloco.position() if c is not None and c.document() is self.document() else -1
        for a, p in palavras(texto):
            r = self.dic.conhece(p)
            if r is None:
                if p not in self.esperando:
                    self.esperando[p] = set()
                    self.fila.append(p)
                self.esperando[p].add(bloco.blockNumber())
            elif r is False:
                if pos == a + len(p):
                    self.adiada = (bloco.blockNumber(), pos)
                else:
                    self.setFormat(a, len(p.encode("utf-16-le")) // 2, self.f)
        if self.fila and not self.relogio.isActive():
            self.relogio.start(120)

    def _trabalhar(self):
        """Consulta o dicionário em fatias curtas, para nunca travar a digitação."""
        if self.dic.erro or self.document() is None:
            self.relogio.stop()
            return
        if self.dic.hunspell is None:
            return
        fim, blocos = time.monotonic() + 0.012, set()
        while self.fila and time.monotonic() < fim:
            p = self.fila.pop()
            onde = self.esperando.pop(p, ())
            if not self.dic.consultar(p):
                blocos |= set(onde)
        for n in blocos:
            self._refazer(n)
        if self.fila:
            self.relogio.start(15)
        else:
            self.relogio.stop()

    def _refazer(self, n):
        b = self.document().findBlockByNumber(n)
        if b.isValid():
            self.rehighlightBlock(b)

    def cursor_andou(self):
        """Quando o cursor sai da palavra que estava sendo digitada, ela passa a valer."""
        if self.adiada and self.document() is not None:
            n, pos = self.adiada
            c = self.cursor()
            if (c.blockNumber(), c.positionInBlock()) != (n, pos):
                self.adiada = None
                self._refazer(n)

    def erro_em(self, bloco, pos):
        """(início, palavra) do erro que cobre a posição, ou None."""
        if self.document() is None or self.dic.hunspell is None:
            return None
        for a, p in palavras(bloco.text()):
            if a <= pos <= a + len(p) and not self.dic.consultar(p):
                return a, p
        return None
