# -*- coding: utf-8 -*-
"""JustiEditor: editor simples de peças jurídicas, lê e salva .docx, gera PDF."""
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

if __name__ == "__main__" and sys.argv[1:2] == ["--autoteste"]:     # antes dos outros, que já olham a pasta do usuário
    import autoteste
    os._exit(autoteste.rodar(sys.argv[2:]))

from PySide6.QtCore import QEvent, QLibraryInfo, QMimeData, QPointF, QRectF, QSize, QSizeF, Qt, QTimer, QTranslator, QUrl, Signal
from PySide6.QtGui import (QAction, QActionGroup, QBrush, QColor, QDesktopServices, QFont, QFontDatabase, QIcon,
                           QKeySequence, QPainter, QPen, QTextBlockFormat, QTextCharFormat,
                           QTextCursor, QTextDocument, QTransform)
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFontComboBox, QFrame,
                               QGraphicsScene, QGraphicsTextItem, QGraphicsView, QHBoxLayout, QLabel, QMainWindow, QMenu,
                               QMessageBox, QSlider, QStyle, QStyleOptionGraphicsItem, QTabBar, QToolButton, QVBoxLayout,
                               QWidget, QWidgetAction)

import autosalvar
import busca
import corretor
import documento as dx
import faixa
import ia
import imagem
import janelas
import listas
import pdf
import preferencias
import recentes
import registro
import tabela
import telas_atualizar
import telas_ia
import unico
from versao import NOME_VERSAO

MIME = "application/x-justieditor"
ICONE = dx.PASTA / "icones" / "justieditor.ico"
SUBSTITUTAS = ["TeX Gyre Bonum", "URW Bookman", "URW Bookman L", "Bookman", "DejaVu Serif"]


def _texto_celula(x):
    b, saida = x.firstCursorPosition().block(), []
    while b.isValid() and b.position() <= x.lastPosition():
        saida.append(b.text())
        b = b.next()
    return "\n".join(saida)


class Folha(QGraphicsTextItem):
    """O texto editável, desenhado sobre as páginas com o timbrado."""

    def __init__(self, doc):
        super().__init__()
        self.doc = doc
        self.setDocument(doc.texto)
        self.setDefaultTextColor(QColor("black"))
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        self.setAcceptDrops(False)
        self.guia = None
        self.alcas = None           # (retângulo da imagem selecionada, escala da tela, imagem)

    def boundingRect(self):
        d = self.doc
        return QRectF(0, 0, dx.px(d.largura), dx.px(d.altura) * max(1, d.texto.pageCount()))

    def paint(self, p, opcao, widget=None):
        larg, alt = dx.px(self.doc.largura), dx.px(self.doc.altura)
        total = max(1, self.doc.texto.pageCount())
        area = opcao.exposedRect
        for n in range(max(0, int(area.top() // alt)), min(total, int(area.bottom() // alt) + 1)):
            p.save()
            p.translate(0, n * alt)
            p.fillRect(QRectF(0, 0, larg, alt), QColor("white"))
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            pdf.desenhar_fundo(p, self.doc, n + 1, total)
            if n:
                p.fillRect(QRectF(0, -5, larg, 10), faixa.mesa())
            p.restore()
        limpa = QStyleOptionGraphicsItem(opcao)     # sem a moldura tracejada de seleção
        limpa.state &= ~(QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_HasFocus)
        super().paint(p, limpa, widget)
        pdf.desenhar_marcadores(p, self.doc, area)
        if self.guia is not None:                   # linha ao arrastar a divisa de uma coluna
            p.setPen(QPen(QColor(faixa.AZUL), 1.5))
            p.drawLine(QPointF(self.guia[0], self.guia[1]), QPointF(self.guia[0], self.guia[2]))
        if self.alcas:
            r, escala, img = self.alcas
            if not img.isNull():                   # por cima do azul da seleção
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                p.fillRect(r, QColor("white"))
                p.drawImage(r, img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor(faixa.AZUL), 1.5 / escala))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(r)
            p.setBrush(QColor("white"))
            for c in (r.topLeft(), r.topRight(), r.bottomLeft(), r.bottomRight()):
                p.drawEllipse(c, 5 / escala, 5 / escala)


class Mesa(QGraphicsView):
    mudou = Signal()

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setBackgroundBrush(faixa.mesa())
        self.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setAcceptDrops(True)
        self.folha = None
        self.divisa = None          # (tabela, coluna, x inicial, retângulo) ao mudar a largura
        self.marca_listas = None
        self.arrasto = None         # (canto fixo x, proporção, centralizada) ao puxar uma alça
        self.dic = corretor.Dicionario()
        self.realce = corretor.Realce(self.dic, lambda: self.folha.textCursor() if self.folha else None)
        self.mudou.connect(self.realce.cursor_andou)
        self.mudou.connect(self.marcar_figura)

    def mostrar(self, doc):
        self.realce.usar(None)
        if self.folha is not None:                  # sai da tela, mas continua viva na guia dela
            self.scene().removeItem(self.folha)
        self.divisa = self.arrasto = self.marca_listas = None
        self.folha = Folha(doc)
        self.scene().addItem(self.folha)
        doc.texto.documentLayout().documentSizeChanged.connect(self._tamanho)
        self._tamanho()
        self.realce.usar(doc.texto)
        self.folha.setFocus()
        self.verticalScrollBar().setValue(0)

    def trocar(self, folha):
        """Volta a mostrar uma peça que já estava aberta em outra guia."""
        self.realce.usar(None)
        self.scene().removeItem(self.folha)
        self.divisa = self.arrasto = self.marca_listas = None
        self.folha = folha
        self.scene().addItem(folha)
        self._tamanho()
        self.realce.usar(folha.doc.texto)

    def _tamanho(self, *_):
        self.folha.prepareGeometryChange()
        self.setSceneRect(self.folha.boundingRect().adjusted(-20, -16, 20, 16))

    def cursor_texto(self):
        return self.folha.textCursor()

    def usar(self, c, foco=True):
        self.folha.setTextCursor(c)
        if foco:
            self.folha.setFocus()
        else:                                       # sem foco o Qt não rola sozinho até o cursor
            linha = c.block().layout().lineForTextPosition(c.positionInBlock())
            r = self.folha.doc.texto.documentLayout().blockBoundingRect(c.block())
            if linha.isValid():
                r = linha.rect().translated(r.topLeft())
            self.ensureVisible(r, 40, 120)
        self.mudou.emit()

    def aplicar(self, funcao):
        """Roda funcao(cursor) como um único passo do Desfazer."""
        c = self.cursor_texto()
        c.beginEditBlock()
        funcao(c)
        c.endEditBlock()
        self.usar(c)

    # ---- área de transferência
    def colar(self):
        """Cola só texto, negrito, itálico e sublinhado. A fonte continua a do documento."""
        dados = QApplication.clipboard().mimeData()
        arquivos = self._imagens_de(dados)
        html = dados.html() if dados.hasHtml() else ""
        if arquivos:
            for a in arquivos:
                self.por_imagem(a)
            return
        if dados.hasImage() and "opaco:" not in html and not dados.text().strip():
            self.por_imagem(QApplication.clipboard().image())
            return

        def frag(c, b, base):
            """Texto e figuras de um bloco colado."""
            it = b.begin()
            while not it.atEnd():
                f, texto = it.fragment().charFormat(), it.fragment().text()
                nome = f.toImageFormat().name() if f.isImageFormat() else ""
                if nome in self.folha.doc.opacos:           # figura ou nota deste mesmo documento
                    c.insertImage(f.toImageFormat())
                elif not f.isImageFormat():
                    novo = QTextCharFormat(base)
                    novo.setFontWeight(QFont.Weight.Bold if f.fontWeight() >= 600 else QFont.Weight.Normal)
                    novo.setFontItalic(f.fontItalic())
                    novo.setFontUnderline(f.fontUnderline() and not f.isAnchor())
                    c.insertText(texto, novo)
                it += 1

        def inserir(c):
            c.removeSelectedText()
            base = QTextCharFormat(dx.sem_celula(c.charFormat()))
            if not html:
                c.insertText(dados.text().replace("\r\n", "\n"), base)
                return
            tmp = QTextDocument()
            tmp.setHtml(html)
            dentro = c.currentTable() is not None
            b, nova_linha, colados, listas_html, teve_tabela = tmp.begin(), False, [], {}, False
            while b.isValid():
                t = QTextCursor(b).currentTable()
                if t is not None and not dentro:
                    while t.parentFrame() is not None and QTextCursor(t.parentFrame().firstCursorPosition()).currentTable():
                        t = t.parentFrame().firstCursorPosition().currentTable()
                    if t.rows() * t.columns() > 1:
                        self._colar_tabela(c, t, frag, base)
                        b, nova_linha, teve_tabela = tmp.findBlock(t.lastPosition() + 1), False, True
                        if b.isValid() and not b.text() and not b.next().isValid():
                            break
                        continue
                if nova_linha:
                    c.insertBlock()
                nova_linha = True
                vazio = not c.block().text()
                l = b.textList()
                if l and vazio and not dentro:
                    if l.itemNumber(b) == 0 or l.objectIndex() not in listas_html:
                        e = l.format().style()
                        E = l.format().Style
                        listas_html[l.objectIndex()] = self.folha.doc.numeracao.criar(
                            {E.ListDecimal: "numero", E.ListLowerAlpha: "letra", E.ListUpperRoman: "romano"}.get(e, "marcador"))
                    f = c.blockFormat()
                    c.setBlockFormat(listas.aplicar(f, self.folha.doc.numeracao, listas_html[l.objectIndex()],
                                                    0, dx.px))
                frag(c, b, base)
                if vazio:
                    colados.append((c.block().position(), len(colados)))
                else:
                    colados.append((None, len(colados)))
                b = b.next()
            if dados.hasFormat(MIME) and not teve_tabela and not dentro:
                itens = json.loads(bytes(dados.data(MIME)).decode("utf-8"))
                if itens["doc"] == self.folha.doc.id and len(itens["blocos"]) == len(colados):
                    k = QTextCursor(c.document())
                    for (pos, _), x in zip(colados, itens["blocos"]):
                        if x and pos is not None:
                            k.setPosition(pos)
                            k.setBlockFormat(listas.aplicar(k.blockFormat(), self.folha.doc.numeracao, *x, dx.px))
        if html or dados.hasText():
            self.aplicar(inserir)

    def _colar_tabela(self, c, t, frag, base):
        """Recria no documento uma tabela copiada do Excel, do Word ou da internet."""
        n = t.columns()
        peso = [1] * n
        for i in range(t.rows()):
            for j in range(n):
                x = t.cellAt(i, j)
                if x.row() == i and x.column() == j and x.columnSpan() == 1:
                    peso[j] = max(peso[j], min(40, max(len(p) for p in _texto_celula(x).split("\n")) + 2))
        total = tabela.util(self.folha.doc)
        minimo = min(850, total // n)
        sobra = total - minimo * n
        larg = [minimo + sobra * p // sum(peso) for p in peso]
        nova = tabela.nova(c, self.folha.doc, t.rows(), n, larg)
        fim = QTextCursor(c)
        for i in range(t.rows()):
            for j in range(n):
                x = t.cellAt(i, j)
                if x.row() != i or x.column() != j:
                    continue
                if x.rowSpan() * x.columnSpan() > 1:
                    nova.mergeCells(i, j, x.rowSpan(), x.columnSpan())
                k = nova.cellAt(i, j).firstCursorPosition()
                b = x.firstCursorPosition().block()
                primeiro, cb = True, QTextCharFormat(dx.estilo_padrao("celula")[1])
                while b.isValid() and b.position() <= x.lastPosition():
                    if not primeiro:
                        k.insertBlock()
                    primeiro = False
                    if b.blockFormat().alignment() & (dx.ALINHA["right"] | dx.ALINHA["center"]):
                        f = QTextBlockFormat()
                        f.setAlignment(b.blockFormat().alignment())
                        k.mergeBlockFormat(f)
                    frag(k, b, cb)
                    b = b.next()
        c.setPosition(fim.position())

    def copiar(self):
        c = self.cursor_texto()
        if not c.hasSelection():
            return
        m, s = QMimeData(), c.selection()
        m.setHtml(s.toHtml())
        m.setText(s.toPlainText())
        if c.currentTable() is None and not c.hasComplexSelection():
            blocos, linhas_, tem_tabela = [], [], False
            rot = self.folha.doc.rotulos()
            for b in self.blocos():
                tem_tabela = tem_tabela or QTextCursor(b).currentTable() is not None
                x = listas.de(b.blockFormat())
                blocos.append(list(x) if x else None)
                a, z = max(0, c.selectionStart() - b.position()), c.selectionEnd() - b.position()
                texto = b.text()[a:z].replace("\u2028", "\n").replace("\ufffc", "")
                linhas_.append((rot[b.blockNumber()][0] + " " if x and a == 0 and b.blockNumber() in rot else "") + texto)
            m.setData(MIME, json.dumps({"doc": self.folha.doc.id, "blocos": blocos}).encode("utf-8"))
            if not tem_tabela:
                m.setText("\n".join(linhas_))
        QApplication.clipboard().setMimeData(m)

    def recortar(self):
        if self.cursor_texto().hasSelection():
            self.copiar()
            self.aplicar(lambda c: c.removeSelectedText())

    # ---- listas
    def blocos(self):
        """Parágrafos da seleção. Em seleção de células, só os das células marcadas."""
        c = self.cursor_texto()
        if c.hasComplexSelection():
            saida = []
            for x in tabela.celulas(c):
                b = x.firstCursorPosition().block()
                while b.isValid() and b.position() <= x.lastPosition():
                    saida.append(b)
                    b = b.next()
            return saida
        b, saida = c.document().findBlock(c.selectionStart()), []
        while b.isValid() and (not saida or b.position() < c.selectionEnd()):
            if not b.blockFormat().property(dx.P_FALSO):
                saida.append(b)
            b = b.next()
        return saida

    def _formatar_blocos(self, blocos, muda):
        def f(c):
            k = QTextCursor(c.document())
            for pos in [b.position() for b in blocos]:
                k.setPosition(pos)
                k.setBlockFormat(muda(k.blockFormat()))
        if blocos:
            self.aplicar(f)

    def lista(self, tipo):
        """Liga a lista nos parágrafos escolhidos, ou desliga se já for dessa."""
        num, blocos = self.folha.doc.numeracao, self.blocos()
        if not blocos:
            return
        atuais = [listas.de(b.blockFormat()) for b in blocos]
        if all(x and num.tipo(x[0]) == tipo for x in atuais):
            self._formatar_blocos(blocos, listas.tirar)
            return
        antes = listas.de(blocos[0].previous().blockFormat()) if blocos[0].previous().isValid() else None
        n = antes[0] if antes and num.tipo(antes[0]) == tipo else num.criar(tipo)

        def muda(f):
            x = listas.de(f)
            f.clearProperty(dx.P_ESTILO)
            return listas.aplicar(f, num, n, x[1] if x else 0, dx.px)
        self._formatar_blocos(blocos, muda)

    def nivel(self, passo):
        num = self.folha.doc.numeracao

        def muda(f):
            n, i = listas.de(f)
            novo = max(0, min(8, i + passo))
            return listas.aplicar(f, num, n, novo, dx.px) if num.nivel(n, novo) else f
        self._formatar_blocos([b for b in self.blocos() if listas.de(b.blockFormat())], muda)

    def _seguintes(self, num):
        """Do parágrafo atual em diante, os que pertencem à mesma lista."""
        b, saida = self.cursor_texto().block(), []
        while b.isValid():
            x = listas.de(b.blockFormat())
            if x and x[0] == num:
                saida.append(b)
            b = b.next()
        return saida

    def _renumerar(self, escolher):
        doc = self.folha.doc
        x = listas.de(self.cursor_texto().blockFormat())
        novo = escolher(doc.numeracao, x[0]) if x else None
        if novo and novo != x[0]:
            self._formatar_blocos(self._seguintes(x[0]), lambda f: listas.aplicar(
                f, doc.numeracao, novo, listas.de(f)[1], dx.px))

    def recomecar(self):
        self._renumerar(lambda n, atual: n.criar(n.tipo(atual)))

    def continuar(self):
        def achar(n, atual):
            b = self.cursor_texto().block().previous()
            while b.isValid():
                x = listas.de(b.blockFormat())
                if x and x[0] != atual and n.tipo(x[0]) == n.tipo(atual):
                    return x[0]
                b = b.previous()
        self._renumerar(achar)

    # ---- tabelas
    def tabela_nova(self, linhas, colunas):
        def f(c):
            t = tabela.nova(c, self.folha.doc, linhas, colunas)
            c.setPosition(t.firstPosition())
        self.aplicar(f)

    def na_tabela(self, funcao, *args):
        if self.cursor_texto().currentTable() is not None:
            self.aplicar(lambda c: funcao(c, *args))

    def _divisa_em(self, ponto):
        """A linha entre colunas que está sob o mouse."""
        lay = self.folha.doc.texto.documentLayout()
        pos = lay.hitTest(ponto, Qt.HitTestAccuracy.FuzzyHit)
        if pos < 0:
            return None
        c = QTextCursor(self.folha.doc.texto)
        c.setPosition(pos)
        t = c.currentTable()
        if t is None:
            return None
        r = lay.frameBoundingRect(t)
        if not r.top() <= ponto.y() <= r.bottom():
            return None
        x = lay.blockBoundingRect(t.cellAt(0, 0).firstCursorPosition().block()).x() \
            - t.cellAt(0, 0).format().toTableCellFormat().leftPadding()
        for i, w in enumerate(dx.larguras(t)):
            x += dx.px(w)
            if abs(x - ponto.x()) < 5 / self.transform().m11():
                return t, i, ponto.x(), r
        return None

    def focusNextPrevChild(self, _):
        return False                                # Tab é do texto, não troca de botão

    # ---- teclado e mouse
    def keyPressEvent(self, e):
        for tecla, funcao in ((QKeySequence.StandardKey.Paste, self.colar), (QKeySequence.StandardKey.Copy, self.copiar),
                              (QKeySequence.StandardKey.Cut, self.recortar)):
            if e.matches(tecla):
                funcao()
                return
        c = self.cursor_texto()
        na_lista = listas.de(c.blockFormat()) if not c.hasSelection() else None
        if e.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            volta = e.key() == Qt.Key.Key_Backtab
            if c.currentTable() is not None:
                self.na_tabela(tabela.vizinha, volta)
                return
            if na_lista and (c.atBlockStart() or volta):
                self.nivel(-1 if volta else 1)
                return
            if volta:
                return
        if na_lista and ((e.key() == Qt.Key.Key_Backspace and c.atBlockStart()) or (
                e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not e.modifiers() and not c.block().text())):
            # Enter num item vazio, ou apagar no começo dele, sai da lista
            self.nivel(-1) if na_lista[1] and e.key() != Qt.Key.Key_Backspace else self._formatar_blocos(
                [c.block()], listas.tirar)
            return
        if e.text() and not c.hasSelection() and c.charFormat().hasProperty(dx.P_FUNDO):
            c.setCharFormat(dx.sem_celula(c.charFormat()))
            self.folha.setTextCursor(c)
        if c.blockFormat().property(dx.P_FALSO) and e.text():
            self.estilo("texto")
        if e.key() in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            self._pagina(-1 if e.key() == Qt.Key.Key_PageUp else 1,
                         bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier))
            return
        enter = e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        c = self.cursor_texto()
        titulo = (enter and not e.modifiers() and c.atBlockEnd() and not c.hasSelection() and c.block().text()
                  and c.blockFormat().property(dx.P_ESTILO) in ("titulo", "subtitulo"))
        if self.figura() and not enter and e.text().isprintable() and e.text():
            c.setPosition(c.selectionEnd())         # digitar não apaga a imagem selecionada
            self.usar(c)
        super().keyPressEvent(e)
        if titulo:                                  # depois do título, volta ao texto normal
            self.estilo("texto")
        self.mudou.emit()

    def _pagina(self, sentido, selecionar):
        barra = self.verticalScrollBar()
        passo = int(self.viewport().height() * 0.9)
        c = self.cursor_texto()
        x = self.folha.doc.texto.documentLayout().blockBoundingRect(c.block()).x()
        barra.setValue(barra.value() + sentido * passo)
        ponto = self.mapToScene(self.viewport().rect().center())
        pos = self.folha.doc.texto.documentLayout().hitTest(QPointF(x + 1, ponto.y()), Qt.HitTestAccuracy.FuzzyHit)
        if pos >= 0:
            c.setPosition(pos, QTextCursor.MoveMode.KeepAnchor if selecionar else QTextCursor.MoveMode.MoveAnchor)
            self.usar(c)

    # ---- imagens
    @staticmethod
    def _imagens_de(dados):
        return [u.toLocalFile() for u in dados.urls()
                if u.isLocalFile() and u.toLocalFile().lower().endswith(imagem.EXTENSOES)] if dados.hasUrls() else []

    def dragEnterEvent(self, e):
        e.acceptProposedAction() if self._imagens_de(e.mimeData()) else e.ignore()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, e):
        pos = self.folha.doc.texto.documentLayout().hitTest(self.mapToScene(e.position().toPoint()),
                                                            Qt.HitTestAccuracy.FuzzyHit)
        c = self.cursor_texto()
        c.setPosition(max(0, pos))
        self.usar(c)
        for a in self._imagens_de(e.mimeData()):
            self.por_imagem(a)
        e.acceptProposedAction()

    def _area_util(self):
        d = self.folha.doc
        t = self.cursor_texto().currentTable()
        if t is not None:
            x = t.cellAt(self.cursor_texto())
            w = dx.larguras(t)[x.column():x.column() + x.columnSpan()]
            return dx.px(max(200, sum(w) - 230)), dx.px(d.altura - d.margens["top"] - d.margens["bottom"]) * 0.8
        return (dx.px(d.largura - d.margens["left"] - d.margens["right"]),
                dx.px(d.altura - d.margens["top"] - d.margens["bottom"]) * 0.9)

    def por_imagem(self, origem):
        """Insere uma imagem (caminho ou QImage) centralizada, em parágrafo próprio."""
        foto = not hasattr(origem, "isNull") and str(origem).lower().endswith((".jpg", ".jpeg", ".webp"))
        img, erro = (origem, "") if hasattr(origem, "isNull") else imagem.ler(origem)
        if img.isNull():
            QMessageBox.warning(self, "JustiEditor", "Não consegui abrir a imagem. %s" % erro)
            return
        img, dados, ext = imagem.codificar(img, foto)
        larg, alt = self._area_util()
        k = min(1.0, larg / img.width(), alt / img.height())
        fig = self.folha.doc.nova_figura(img, dados, ext, img.width() * k, img.height() * k)
        fp, _ = dx.estilo_padrao()
        fp.setAlignment(dx.ALINHA["center"])
        fp.setLineHeight(100 * dx.ALTURA_LINHA, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)

        def f(c):
            if c.currentTable() is not None:        # na célula entra junto do texto
                c.setPosition(c.position())
                c.insertImage(fig)
                return
            c.setPosition(c.selectionEnd())
            if c.block().text():
                c.movePosition(QTextCursor.MoveOperation.EndOfBlock)
                c.insertBlock(fp)
            else:
                fp.setPageBreakPolicy(c.blockFormat().pageBreakPolicy())
                c.setBlockFormat(fp)
            c.insertImage(fig)
            c.insertBlock(*dx.estilo_padrao())
        self.aplicar(f)

    def figura_em(self, pos):
        """(posição, formato, retângulo na folha) se houver imagem editável nessa posição."""
        doc = self.folha.doc
        if pos < 0 or doc.texto.characterAt(pos) != "\ufffc":
            return None
        c = QTextCursor(doc.texto)
        c.setPosition(pos + 1)
        f = c.charFormat().toImageFormat()
        if f.name() not in doc.figuras:
            return None
        b = doc.texto.findBlock(pos)
        rel = pos - b.position()
        linha = b.layout().lineForTextPosition(rel)
        if not linha.isValid():
            return None
        canto = doc.texto.documentLayout().blockBoundingRect(b).topLeft()
        x = linha.cursorToX(rel)
        x = x[0] if isinstance(x, tuple) else x
        return pos, f, QRectF(canto.x() + x, canto.y() + linha.y() + linha.ascent() - f.height(),
                              f.width(), f.height())

    def figura(self):
        """A imagem selecionada, ou None."""
        c = self.cursor_texto()
        return self.figura_em(c.selectionStart()) if c.selectionEnd() - c.selectionStart() == 1 else None

    def marcar_figura(self):
        fig = self.figura()
        self.folha.alcas = (fig[2], self.transform().m11(), self.imagem_original()) if fig else None
        self.folha.update()

    def trocar_figura(self, novo):
        """Aplica outro formato à imagem selecionada, sem perder a seleção."""
        fig = self.figura()
        if not fig:
            return

        def f(c):
            c.setPosition(fig[0])
            c.setPosition(fig[0] + 1, QTextCursor.MoveMode.KeepAnchor)
            c.insertImage(novo)
            c.setPosition(fig[0])
            c.setPosition(fig[0] + 1, QTextCursor.MoveMode.KeepAnchor)
        self.aplicar(f)

    def dimensionar(self, largura):
        """Muda a largura mantendo a proporção e sem sair da área de texto."""
        fig = self.figura()
        if not fig:
            return
        f = fig[1]
        prop = f.height() / f.width()
        maxl, maxa = self._area_util()
        largura = max(12.0, min(largura, maxl, maxa / prop))
        if abs(largura - f.width()) < 0.5:
            return
        f.setWidth(largura)
        f.setHeight(largura * prop)
        self.trocar_figura(f)

    def imagem_original(self):
        fig = self.figura()
        return self.folha.doc.texto.resource(QTextDocument.ResourceType.ImageResource.value,
                                             QUrl(fig[1].name())) if fig else None

    def refazer_figura(self, img, largura):
        """Troca os pontos da imagem (giro, recorte, outra foto)."""
        atual = self.figura()[1].name()
        midias = self.folha.doc.opacos[atual][0][0]
        foto = b".jpg" in midias or b".jpeg" in midias
        img, dados, ext = imagem.codificar(img, foto)
        maxl, maxa = self._area_util()
        k = min(largura, maxl, maxa * img.width() / img.height()) / img.width()
        self.trocar_figura(self.folha.doc.nova_figura(img, dados, ext, img.width() * k, img.height() * k))

    def girar(self):
        fig = self.figura()
        if fig:
            self.refazer_figura(self.imagem_original().transformed(QTransform().rotate(90)), fig[1].height())

    def recortar_figura(self):
        fig = self.figura()
        if not fig:
            return
        img = self.imagem_original()
        j = imagem.Recorte(img, self.window())
        if j.exec() == QDialog.DialogCode.Accepted:
            nova = j.resultado()
            self.refazer_figura(nova, fig[1].width() * nova.width() / img.width())

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            ponto = self.mapToScene(e.position().toPoint())
            fig = self.figura()
            if fig:
                r, raio = fig[2], 11 / self.transform().m11()
                for canto, fixo in ((r.topLeft(), r.right()), (r.bottomLeft(), r.right()),
                                    (r.topRight(), r.left()), (r.bottomRight(), r.left())):
                    if abs(canto.x() - ponto.x()) < raio and abs(canto.y() - ponto.y()) < raio:
                        centro = bool(self.cursor_texto().blockFormat().alignment() & dx.ALINHA["center"])
                        self.arrasto = (r.center().x() if centro else fixo, 2 if centro else 1, r)
                        return
            self.divisa = self._divisa_em(ponto)
            if self.divisa:
                return
            pos = self.folha.doc.texto.documentLayout().hitTest(ponto, Qt.HitTestAccuracy.FuzzyHit)
            for x in (pos, pos - 1):
                fig = self.figura_em(x)
                if fig and fig[2].contains(ponto):
                    c = self.cursor_texto()
                    c.setPosition(x)
                    c.setPosition(x + 1, QTextCursor.MoveMode.KeepAnchor)
                    self.usar(c)
                    return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.divisa:
            r = self.divisa[3]
            self.folha.guia = (self.mapToScene(e.position().toPoint()).x(), r.top(), r.bottom())
            self.folha.update()
            return
        if self.arrasto:
            fixo, vezes, r = self.arrasto
            larg = max(12.0, min(self._area_util()[0], abs(self.mapToScene(e.position().toPoint()).x() - fixo) * vezes))
            novo = QRectF(r.topLeft(), QSizeF(larg, larg * r.height() / r.width()))
            if vezes == 2:
                novo.moveLeft(fixo - larg / 2)
            elif fixo == r.right():
                novo.moveRight(fixo)
            self.folha.alcas = (novo, self.transform().m11(), self.folha.alcas[2])
            self.folha.update()
            return
        super().mouseMoveEvent(e)
        if not e.buttons():
            na_divisa = self._divisa_em(self.mapToScene(e.position().toPoint())) is not None
            self.viewport().setCursor(Qt.CursorShape.SplitHCursor if na_divisa else Qt.CursorShape.IBeamCursor)
        if e.buttons() & Qt.MouseButton.LeftButton:     # rola a folha ao selecionar para fora da tela
            y, h = e.position().y(), self.viewport().height()
            desvio = y if y < 0 else max(0, y - h)
            if desvio:
                self.verticalScrollBar().setValue(int(self.verticalScrollBar().value() + desvio / 3))

    def mouseReleaseEvent(self, e):
        if self.divisa:
            t, i, x, _ = self.divisa
            self.divisa, self.folha.guia = None, None
            d = dx.tw(self.mapToScene(e.position().toPoint()).x() - x)
            if abs(d) > 20:
                self.aplicar(lambda c: tabela.arrastar(t, self.folha.doc, i, d))
            self.folha.update()
            return
        if self.arrasto:
            self.arrasto = None
            self.dimensionar(self.folha.alcas[0].width())
            self.marcar_figura()
            return
        super().mouseReleaseEvent(e)
        self.mudou.emit()

    def contextMenuEvent(self, e):
        m = QMenu(self)
        lay = self.folha.doc.texto.documentLayout()
        pos = lay.hitTest(self.mapToScene(e.pos()), Qt.HitTestAccuracy.ExactHit)
        bloco = self.folha.doc.texto.findBlock(pos) if pos >= 0 else None
        erro = self.realce.erro_em(bloco, pos - bloco.position()) if bloco else None
        if erro:
            a, p = erro
            inicio = bloco.position() + a
            sugestoes = self.dic.sugerir(p)
            for s in sugestoes:
                acao = m.addAction(s, lambda s=s: self.corrigir(inicio, len(p), s))
                f = acao.font()
                f.setBold(True)
                acao.setFont(f)
            if not sugestoes:
                m.addAction("Sem sugestões").setEnabled(False)
            m.addAction("Adicionar \"%s\" ao dicionário" % p, lambda: self.aprender(p))
            m.addSeparator()
        tem = self.cursor_texto().hasSelection()
        m.addAction("Recortar", self.recortar).setEnabled(tem)
        m.addAction("Copiar", self.copiar).setEnabled(tem)
        m.addAction("Colar", self.colar)
        if self.figura():
            m.addSeparator()
            m.addAction("Girar imagem", self.girar)
            m.addAction("Recortar imagem", self.recortar_figura)
        m.exec(e.globalPos())

    def corrigir(self, inicio, tamanho, nova):
        def f(c):
            c.setPosition(inicio + 1)
            formato = c.charFormat()
            c.setPosition(inicio)
            c.setPosition(inicio + tamanho, QTextCursor.MoveMode.KeepAnchor)
            c.insertText(nova, formato)
        self.aplicar(f)

    def formalizaveis(self, tudo, so_corrigir=False):
        """([(número do bloco, texto)], motivo) do que pode ir para a IA."""
        if tudo:
            blocos, b = [], self.folha.doc.texto.begin()
            while b.isValid():
                blocos.append(b)
                b = b.next()
        else:
            blocos = self.blocos()
        saida, motivo = [], ""
        for b in blocos:
            t = b.text()
            if not re.search(r"[^\W\d_]{2}" if so_corrigir else r"\w+\W+\w+\W+\w+", t):
                continue                            # vazio ou curto demais
            if "\ufffc" in t:
                motivo = "Este parágrafo tem imagem, nota ou campo no meio, e a IA poderia apagar. Mude à mão."
                continue
            if tudo:
                it, caixa = b.begin(), True
                while not it.atEnd():
                    caixa = caixa and it.fragment().charFormat().fontCapitalization() == QFont.Capitalization.AllUppercase
                    it += 1
                citacao = b.blockFormat().leftMargin() > 20 and not listas.de(b.blockFormat())
                fixo = caixa or t.isupper() or QTextCursor(b).currentTable() is not None
                if citacao or (fixo and not so_corrigir):
                    continue                        # título, citação e tabela ficam como estão
            saida.append((b.blockNumber(), t))
        return saida, motivo

    def reescrever(self, novos):
        """Troca só as palavras que mudaram, para negrito e itálico do resto continuarem."""
        def f(c):
            for n, novo in novos:
                b = c.document().findBlockByNumber(n)
                inicio = b.position()
                for a, z, texto in ia.trocas(b.text(), novo):
                    c.setPosition(inicio + min(a + 1 if z > a or a == 0 else a, b.length() - 1))
                    formato = dx.sem_celula(c.charFormat())
                    c.setPosition(inicio + a)
                    c.setPosition(inicio + z, QTextCursor.MoveMode.KeepAnchor)
                    c.insertText(texto, formato)
        if novos:
            self.aplicar(f)

    def aprender(self, palavra):
        try:
            self.dic.adicionar(palavra)
        except OSError as e:
            QMessageBox.warning(self, "JustiEditor", "Não consegui guardar a palavra:\n%s" % e)
        self.realce.rehighlight()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.window().zoom.setValue(self.window().zoom.value() + (10 if e.angleDelta().y() > 0 else -10))
        else:
            super().wheelEvent(e)

    # ---- formatação
    def estilo(self, nome):
        if self.cursor_texto().currentTable() is not None:
            self._estilo_celula(nome)
            return
        fp, fr = dx.estilo_padrao(nome)

        def f(c):
            a, b = c.selectionStart(), c.selectionEnd()
            t = QTextCursor(c.document())
            t.setPosition(a)
            t.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            t.setPosition(b, QTextCursor.MoveMode.KeepAnchor)
            t.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            quebra = t.document().findBlock(a).blockFormat().pageBreakPolicy()
            t.setBlockFormat(fp)
            t.mergeBlockCharFormat(fr)
            t.mergeCharFormat(fr)
            t.setPosition(a)                       # não perder a quebra de página existente
            b1 = t.blockFormat()
            b1.setPageBreakPolicy(quebra)
            t.setBlockFormat(b1)
            if not c.hasSelection():
                c.mergeCharFormat(fr)
        self.aplicar(f)

    def _estilo_celula(self, nome):
        """Dentro da tabela o padrão é mais compacto: sem espaço depois e entrelinha simples."""
        fp, fr = dx.estilo_padrao("celula")
        if nome != "texto":
            fr.setFontWeight(QFont.Weight.Bold)
            fr.setFontCapitalization(QFont.Capitalization.AllUppercase)
            fp.setAlignment(dx.ALINHA["center" if nome == "titulo" else "left"])
        blocos = self.blocos()

        def f(c):
            for b in blocos:
                t = QTextCursor(b)
                t.setBlockFormat(fp)
                t.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
                t.mergeCharFormat(fr)
                t.mergeBlockCharFormat(fr)
            if not c.hasSelection():
                c.mergeCharFormat(fr)
        self.aplicar(f)

    def caixa(self, modo):
        """Passa a seleção para maiúsculas, minúsculas ou Primeira Maiúscula."""
        def f(c):
            a, b = c.selectionStart(), c.selectionEnd()
            pedacos, bl = [], c.document().findBlock(a)
            while bl.isValid() and bl.position() < b:
                it = bl.begin()
                while not it.atEnd():
                    x = it.fragment()
                    i, j = max(a, x.position()), min(b, x.position() + x.length())
                    if i < j and not x.charFormat().isImageFormat():
                        pedacos.append((i, j, x.charFormat()))
                    it += 1
                bl = bl.next()
            for i, j, fmt in reversed(pedacos):
                t = QTextCursor(c.document())
                t.setPosition(i)
                antes = c.document().characterAt(i - 1) if i else " "
                t.setPosition(j, QTextCursor.MoveMode.KeepAnchor)
                texto = t.selectedText()
                if modo == "primeira":
                    novo, ant = [], antes
                    for l in texto:
                        novo.append(l.lower() if ant.isalpha() else l.upper())
                        ant = l
                    novo = "".join(novo)
                else:
                    novo = texto.upper() if modo == "maiusculas" else texto.lower()
                fmt.setFontCapitalization(QFont.Capitalization.MixedCase)
                if len(novo) == len(texto):
                    t.insertText(novo, fmt)
            c.setPosition(a)
            c.setPosition(b, QTextCursor.MoveMode.KeepAnchor)
        if self.cursor_texto().hasSelection():
            self.aplicar(f)

    def paragrafo(self, **muda):
        """entrelinha=1.5, depois=pt ou recuo=+1/-1 nos parágrafos selecionados."""
        if "recuo" in muda and any(listas.de(b.blockFormat()) for b in self.blocos()):
            self.nivel(muda["recuo"])
            return

        def f(c):
            t = QTextCursor(c.document())
            for b in blocos:
                m = QTextBlockFormat()
                if "entrelinha" in muda:
                    m.setLineHeight(muda["entrelinha"] * 100 * dx.ALTURA_LINHA,
                                    QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
                if "depois" in muda:
                    m.setBottomMargin(dx.px(muda["depois"] * 20))
                if "recuo" in muda:
                    m.setLeftMargin(min(dx.px(708 * 8), max(0, b.blockFormat().leftMargin()
                                                           + muda["recuo"] * dx.px(708))))
                t.setPosition(b.position())
                t.mergeBlockFormat(m)
        blocos = self.blocos()
        self.aplicar(f)

    def inserir(self, texto):
        self.aplicar(lambda c: c.insertText(texto))

    def quebra(self):
        if self.cursor_texto().currentTable() is not None:
            return

        def f(c):
            c.insertBlock()
            b = c.blockFormat()
            b.setPageBreakPolicy(b.PageBreakFlag.PageBreak_AlwaysBefore)
            c.setBlockFormat(b)
        self.aplicar(f)


class Guia:
    """Uma peça aberta."""
    ultimo = 0

    def __init__(self, janela):
        Guia.ultimo = self.numero = Guia.ultimo + 1
        self.doc = self.folha = None
        self.rolagem, self.recado = 0, ""
        self.auto = autosalvar.AutoSalvar()
        self.auto.avisou.connect(lambda t: janela.recado(self, t))


def _mesmo(a, b):
    return bool(a and b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


class Janela(QMainWindow):
    doc = property(lambda self: self.guia.doc)
    auto = property(lambda self: self.guia.auto)

    def __init__(self):
        super().__init__()
        self.guia = Guia(self)
        self.guias, self.fila = [self.guia], []
        self.mesa = Mesa()
        self.busca = busca.Barra(self.mesa)
        centro = QWidget()
        pilha = QVBoxLayout(centro)
        pilha.setContentsMargins(0, 0, 0, 0)
        pilha.setSpacing(0)
        pilha.addWidget(self.busca)
        pilha.addWidget(self.mesa, 1)
        self.recentes, self.aba_volta = recentes.Pagina(ICONE), "Início"
        self.recentes.hide()
        self.recentes.abrir.connect(self.abrir_recente)
        self.recentes.pasta.connect(self.abrir)
        self.recentes.sair.connect(self._sair_recentes)
        pilha.addWidget(self.recentes, 1)
        self.setCentralWidget(centro)
        self.resize(1100, 860)
        self._montar()
        self.mesa.mudou.connect(self.atualizar)

    def _acao(self, texto, funcao, atalho=None, dica=None, marcavel=False):
        a = QAction(texto, self)
        if marcavel:
            a.setCheckable(True)
        a.triggered.connect(lambda *_: (texto != "Recentes" and self._sair_recentes(), funcao()))
        if atalho:
            a.setShortcut(QKeySequence(atalho))
        a.setToolTip((dica or texto) + (" (%s)" % QKeySequence(atalho).toString() if atalho else ""))
        return a

    def _montar(self):
        def ac(nome, texto, funcao, tecla=None, dica=None, marca=False):
            a = self._acao(texto, funcao, tecla, dica, marca)
            if nome:
                a.setIcon(faixa.icone(nome))
                a.setProperty("icone", nome)
            self.addAction(a)               # sem menu, é a janela que atende os atalhos
            return a
        m, bt, linhas = self.mesa, faixa.botao, faixa.linhas
        novo = ac("novo", "Nova peça", self.novo, "Ctrl+N", "Nova peça no papel timbrado")
        abrir = ac("abrir", "Abrir", self.abrir, "Ctrl+O", "Abrir .docx")
        salvar = ac("salvar", "Salvar", self.salvar, "Ctrl+S", "Salvar em .docx")
        self.ver_original = ac("original_guia", "Ver original", self.abrir_original,
                               dica="Abre em outra guia a peça como estava antes de você mexer")
        self.ver_original.setEnabled(False)
        ac(None, "Fechar guia", lambda: self.fechar_guia(self.guias.index(self.guia)), "Ctrl+W")
        ac(None, "Próxima guia", lambda: self._andar_guia(1), "Ctrl+Tab")
        ac(None, "Guia anterior", lambda: self._andar_guia(-1), "Ctrl+Shift+Tab")
        como = ac("como", "Salvar como", self.salvar_como, "Ctrl+Shift+S")
        gerar = ac("pdf", "Salvar em PDF", self.gerar_pdf, "Ctrl+P")
        desfazer = ac("desfazer", "Desfazer", lambda: self._historico("undo"), "Ctrl+Z")
        refazer = ac("refazer", "Refazer", lambda: self._historico("redo"), "Ctrl+Y")
        colar = ac("colar", "Colar", m.colar, dica="Colar (Ctrl+V)")
        recortar = ac("recortar", "Recortar", m.recortar, dica="Recortar (Ctrl+X)")
        copiar = ac("copiar", "Copiar", m.copiar, dica="Copiar (Ctrl+C)")
        localizar = ac("localizar", "Localizar", self.busca.abrir, "Ctrl+F")
        substituir = ac("substituir", "Substituir", lambda: self.busca.abrir(True), "Ctrl+H")
        self.corrigir = ac("corretor", "Corretor", self._corretor, "F7", "Liga e desliga o corretor", True)
        self.corrigir.setChecked(True)

        self.fonte = QFontComboBox()
        self.fonte.setFontFilters(QFontComboBox.FontFilter.ScalableFonts)
        self.fonte.setFixedWidth(196)
        self.fonte.setToolTip("Tipo de letra")
        self.fonte.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.fonte.textActivated.connect(self._fonte)
        self.tamanho = QComboBox()
        self.tamanho.addItems([str(x) for x in (8, 9, 10, 11, 12, 13, 14, 16, 18, 20, 24, 28, 36)])
        self.tamanho.setFixedWidth(62)
        self.tamanho.setToolTip("Tamanho da letra")
        self.tamanho.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.tamanho.textActivated.connect(self._tamanho)
        maior = ac(None, "A+", lambda: self._passo(1), "Ctrl+]", "Aumentar letra")
        menor = ac(None, "A-", lambda: self._passo(-1), "Ctrl+[", "Diminuir letra")
        self.negrito = ac(None, "N", self._negrito, "Ctrl+B", "Negrito", True)
        self.italico = ac(None, "I", self._italico, "Ctrl+I", "Itálico", True)
        self.sublinhado = ac(None, "S", self._sublinhado, "Ctrl+U", "Sublinhado", True)
        self.riscado = ac(None, "ab", self._riscado, dica="Riscado", marca=True)
        letras = []
        for a, muda in ((self.negrito, QFont.setBold), (self.italico, QFont.setItalic),
                        (self.sublinhado, QFont.setUnderline), (self.riscado, QFont.setStrikeOut)):
            b = bt(a)
            f = QFont(dx.FONTE, 11)
            muda(f, True)
            b.setFont(f)
            letras.append(b)
        self.cor = faixa.BotaoCor("letra", "C00000", faixa.CORES_LETRA, "Cor da letra")
        self.cor.escolheu.connect(self._cor)
        self.marca = faixa.BotaoCor("realce", "FFFF00", [v[1:].upper() for v in dx.CORES.values()],
                                    "Realçar o texto")
        self.marca.escolheu.connect(self._realce)
        caixa = self._menu("Aa", "Maiúsculas e minúsculas do texto selecionado", (
            ("MAIÚSCULAS", lambda: m.caixa("maiusculas")), ("minúsculas", lambda: m.caixa("minusculas")),
            ("Primeira Maiúscula", lambda: m.caixa("primeira"))))

        grupo = QActionGroup(self)
        self.alinhar = {}
        for nome, dica, tecla in (("left", "Alinhar à esquerda", "Ctrl+L"), ("center", "Centralizar", "Ctrl+E"),
                                  ("right", "Alinhar à direita", "Ctrl+R"), ("both", "Justificar", "Ctrl+J")):
            a = ac(nome, "", lambda n=nome: self._alinhar(n), tecla, dica, True)
            grupo.addAction(a)
            self.alinhar[nome] = a
        espaco = self._menu("espaco", "Espaço entre linhas e parágrafos", [
            ("Entrelinhas %s" % n, lambda v=v: m.paragrafo(entrelinha=v))
            for n, v in (("simples", 1.0), ("1,15", 1.15), ("1,5 (padrão)", 1.5), ("2,0", 2.0))] + [None] + [
            ("Com espaço depois do parágrafo", lambda: m.paragrafo(depois=10)),
            ("Sem espaço depois do parágrafo", lambda: m.paragrafo(depois=0))])
        menos = ac("recuo_menos", "", lambda: m.paragrafo(recuo=-1), dica="Diminuir recuo")
        mais = ac("recuo_mais", "", lambda: m.paragrafo(recuo=1), dica="Aumentar recuo, para citação")

        cartoes = []
        for texto, nome, dica in (("Título", "titulo", "Centralizado, 14, negrito, caixa alta"),
                                  ("Subtítulo", "subtitulo", "Negrito, caixa alta"),
                                  ("Texto", "texto", "Volta ao padrão: Bookman 12, justificado, 1,5, sem cor")):
            b = bt(ac(None, texto, lambda n=nome: m.estilo(n), dica=dica), nome="cartao")
            f = QFont(dx.FONTE, 13 if nome == "titulo" else 11)
            f.setBold(nome != "texto")
            b.setFont(f)
            b.setMinimumHeight(60)
            cartoes.append(b)

        numerar = self._menu("numerada", "Lista numerada", [
            (t, lambda n=n: m.lista(n)) for t, n in (
                ("1.  a)  i.", "numero"), ("1)  a)  i)", "parentese"), ("a)  1)  i)", "letra"),
                ("I.  a)  1)", "romano"), ("1.  1.1.  1.1.1.", "multi"))] + [None] + [
            ("Recomeçar do 1", m.recomecar), ("Continuar a numeração anterior", m.continuar),
            ("Tirar da lista", lambda: m._formatar_blocos(m.blocos(), listas.tirar))])
        marcar = ac("marcada", "", lambda: m.lista("marcador"), dica="Lista com marcadores")
        ac(None, "Recentes", lambda: self.faixa.abrir("Recentes"), "Ctrl+Shift+O")
        formal = ac("formalizar", "Formalizar", self.formalizar, "Ctrl+Shift+F",
                    "Reescrever o parágrafo do cursor ou os selecionados")
        formal_tudo = ac("peca_ia", "Formalizar tudo", lambda: self.formalizar(True),
                         dica="Formalizar todos os parágrafos, menos títulos e citações")
        certo = ac("corrigir_ia", "Corrigir", lambda: self.formalizar(False, True), "Ctrl+Shift+G",
                   "Só acentos, ortografia e pontuação do parágrafo do cursor ou dos selecionados, sem reescrever")
        certo_tudo = ac("peca_certa", "Corrigir tudo", lambda: self.formalizar(True, True),
                        dica="Corrigir a peça inteira, inclusive títulos e tabelas. Citações recuadas ficam como estão")
        regras = ac("regras", "Configurar Formalizar", lambda: telas_ia.ConfigurarFormalizar(self).exec(),
                    dica="As regras que a IA segue ao reescrever")
        ligar = ac("ligar_ia", "Configurar IA", lambda: telas_ia.ConfigurarIA(self).exec(),
                   dica="Endereço e chave da IA do escritório")
        padrao = ac("padrao", "Abrir .docx aqui", self.tornar_padrao, dica="Usar o JustiEditor como programa padrão de .docx")
        sobre = ac("sobre", "Sobre", lambda: janelas.Sobre(self, NOME_VERSAO, ICONE).exec())

        folha = ac("papel", "Papel timbrado", lambda: telas_atualizar.escolher_papel(self), dica="Escolher o timbrado das peças novas")
        self.atualizacao = telas_atualizar.Atualizar(self)
        nova_versao = ac("atualizar", "Atualizar", lambda: self.atualizacao.procurar(), dica="Procurar versão nova")

        tab = QToolButton()
        tab.setText("Tabela")
        tab.setIcon(faixa.icone("tabela"))
        tab.setProperty("icone", "tabela")
        tab.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        tab.setIconSize(QSize(26, 26))
        tab.setMinimumSize(68, 66)
        tab.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        tab.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu_tab, grade, item = QMenu(tab), janelas.Grade(), QWidgetAction(tab)
        item.setDefaultWidget(grade)
        menu_tab.addAction(item)
        grade.escolheu.connect(lambda l, c: (menu_tab.close(), m.tabela_nova(l, c)))
        tab.setMenu(menu_tab)

        def tb(icone, texto, funcao, *args, dica=None):
            return ac(icone, texto, lambda: m.na_tabela(funcao, *args), dica=dica or texto)
        acoes_tab = [[bt(tb("linha_acima", "Linha acima", tabela.linha, False)),
                      bt(tb("linha_abaixo", "Linha abaixo", tabela.linha, True)),
                      bt(tb("tira_linha", "Excluir linha", tabela.excluir_linhas))],
                     [bt(tb("col_esq", "Coluna à esquerda", tabela.coluna, False)),
                      bt(tb("col_dir", "Coluna à direita", tabela.coluna, True)),
                      bt(tb("tira_col", "Excluir coluna", tabela.excluir_colunas))]]
        self.larg_col = QDoubleSpinBox()
        self.larg_col.setRange(0.5, 30)
        self.larg_col.setDecimals(1)
        self.larg_col.setSuffix(" cm")
        self.larg_col.setKeyboardTracking(False)
        self.larg_col.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.larg_col.setFixedWidth(80)
        self.larg_col.setToolTip("Largura da coluna")
        self.larg_col.valueChanged.connect(lambda v: m.na_tabela(tabela.largura, self.doc, round(v / 2.54 * 1440)))
        self.fundo = faixa.BotaoCor("fundo", tabela.CABECALHO, [tabela.CABECALHO, "D9E2F3", "FFF2CC", "E2EFDA", "FBE4D5",
                                    "D9D9D9", "BFBFBF", "FFE599", "C6E0B4", "F4B6B6"], "Cor de fundo da célula")
        self.fundo.escolheu.connect(lambda cor: m.na_tabela(tabela.fundo, cor))

        por = ac("imagem", "Imagem", self._imagem, dica="Inserir imagem do computador")
        quebra = ac("quebra", "Nova página", m.quebra, "Ctrl+Return", "Começar outra página")
        simbolos = [bt(ac(None, x, lambda x=x: m.inserir(x), dica=d)) for x, d in (
            ("§", "Parágrafo de lei"), ("º", "Ordinal masculino"), ("ª", "Ordinal feminino"), ("°", "Grau"),
            ("“", "Abre aspas"), ("”", "Fecha aspas"), ("•", "Marcador"), ("½", "Meio"))]

        self.largura = QDoubleSpinBox()
        self.largura.setRange(0.5, 30)
        self.largura.setDecimals(1)
        self.largura.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.largura.setFixedWidth(80)
        self.largura.setSingleStep(0.5)
        self.largura.setSuffix(" cm")
        self.largura.setKeyboardTracking(False)
        self.largura.setToolTip("Largura da imagem")
        self.largura.valueChanged.connect(lambda v: m.dimensionar(v / 2.54 * dx.DPI))
        cheia = ac("largura", "Largura total", lambda: m.dimensionar(9999), dica="Ocupar toda a largura")
        original = ac("original", "Original", lambda: m.dimensionar(m.imagem_original().width()))
        girar = ac("girar", "Girar", m.girar, dica="Girar 90 graus")
        cortar = ac("cortar", "Recortar", m.recortar_figura, dica="Escolher a parte da imagem que fica")
        outra = ac("substituir", "Trocar", self._trocar_imagem, dica="Pôr outra imagem no lugar")
        apagar = ac("lixo", "Excluir", lambda: m.aplicar(lambda c: c.removeSelectedText()), dica="Excluir imagem")

        fx = self.faixa = faixa.Faixa(ICONE)
        fx.aba("Arquivo", [("Documento", linhas([bt(a, True) for a in (novo, abrir, salvar, como, self.ver_original)])),
                           ("Protocolo", linhas([bt(gerar, True)])),
                           ("Programa", linhas([bt(a, True) for a in (folha, padrao, nova_versao, sobre)]))])
        fx.aba("Recentes", [])                      # não tem botões: abre a tela inteira
        fx.abas["Recentes"].toggled.connect(self._recentes)
        fx.aba("Início", [
            ("Área de transferência", self._ao_lado([bt(colar, True)], linhas([bt(recortar)], [bt(copiar)]))),
            ("Fonte", linhas([self.fonte, self.tamanho, bt(maior), bt(menor)],
                             letras + [self.cor, self.marca, caixa])),
            ("Parágrafo", linhas([bt(a) for a in self.alinhar.values()] + [numerar], [espaco, bt(menos), bt(mais), bt(marcar)])),
            ("Padrão do escritório", linhas(cartoes))])
        fx.aba("Inserir", [("Conteúdo", linhas([tab, bt(por, True)])), ("Página", linhas([bt(quebra, True)])),
                           ("Símbolos", linhas(simbolos[:4], simbolos[4:]))])
        fx.aba("Revisar", [("Ortografia", linhas([bt(self.corrigir, True)])),
                           ("Busca", linhas([bt(localizar, True), bt(substituir, True)]))])
        fx.aba("IA", [("Corrigir sem reescrever", linhas([bt(certo, True), bt(certo_tudo, True)])),
                      ("Reescrever em linguagem formal", linhas([bt(formal, True), bt(formal_tudo, True)])),
                      ("Configurações", linhas([bt(regras, True), bt(ligar, True)]))])
        fx.aba("Imagem", [("Tamanho", self._ao_lado([bt(cheia, True), bt(original, True)], linhas([self.largura]))),
                          ("Ajustes", linhas([bt(a, True) for a in (girar, cortar, outra, apagar)])),
                          ("Posição", linhas([bt(self.alinhar[n]) for n in ("left", "center", "right")]))])
        fx.aba("Tabela", [
            ("Linhas e colunas", linhas(*acoes_tab)),
            ("Células", linhas([bt(tb("mesclar", "Mesclar", tabela.mesclar, dica="Juntar as células selecionadas"), True),
                                bt(tb("dividir", "Dividir", tabela.dividir, dica="Desfazer a mescla"), True)])),
            ("Largura", linhas([self.larg_col], [bt(tb("igualar", "Igualar", tabela.igualar,
                                                       dica="Deixar as colunas iguais"), texto=True)])),
            ("Aparência", self._ao_lado(
                [bt(tb("cabecalho", "Cabeçalho", tabela.cabecalho,
                       dica="Primeira linha em destaque, repetida em cada página"), True)],
                linhas([bt(tb("bordas", "Com bordas", tabela.bordas, True)),
                        bt(tb("sem_bordas", "Sem bordas", tabela.bordas, False))], [self.fundo]))),
            ("Texto", linhas([bt(self.alinhar[n]) for n in ("left", "center", "right")])),
            ("Tabela", linhas([bt(tb("lixo", "Excluir", tabela.excluir, dica="Excluir a tabela inteira"), True)]))])
        fx.abas["Imagem"].hide()
        fx.abas["Tabela"].hide()
        fx.abrir("Início")
        for nome, b in fx.abas.items():
            b.toggled.connect(lambda on, n=nome: on and n != "Recentes" and setattr(self, "aba_volta", n))
        for w in (bt(desfazer), bt(refazer), bt(salvar)):
            fx.topo.addWidget(w)
        fx.topo.addSpacing(8)
        self.tema = janelas.ChaveTema(faixa.ESCURO)
        self.tema.toggled.connect(self.mudar_tema)
        fx.topo.addWidget(self.tema)
        fx.topo.addSpacing(10)
        fx.topo.addWidget(bt(gerar, texto=True, nome="principal"))
        principal = fx.topo.itemAt(fx.topo.count() - 1).widget()
        principal.setIcon(faixa.icone("pdf", "#ffffff"))
        principal.setProperty("icone", "pdf")
        principal.setProperty("icone_branco", True)
        self.busca.setObjectName("busca")
        self.busca.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.centralWidget().layout().insertWidget(0, fx)
        self.barra = QTabBar()
        self.barra.setTabsClosable(True)
        self.barra.setMovable(True)
        self.barra.setDrawBase(False)
        self.barra.setExpanding(False)
        self.barra.setElideMode(Qt.TextElideMode.ElideMiddle)
        self.barra.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.barra.setTabData(self.barra.addTab("Sem título"), self.guia.numero)
        self.barra.currentChanged.connect(lambda i: i >= 0 and self._mostrar(self._da_barra(i)))
        self.barra.tabBarClicked.connect(lambda i: i >= 0 and self._sair_recentes())
        self.barra.tabCloseRequested.connect(self.fechar_guia)
        self.barra.tabMoved.connect(self._arrastada)
        mais_guia = bt(ac("mais_guia", "", self.novo, dica="Nova peça em outra guia"))
        fila = QFrame()
        fila.setObjectName("guias")
        h = QHBoxLayout(fila)
        h.setContentsMargins(8, 0, 8, 0)
        h.setSpacing(4)
        h.addWidget(self.barra)
        h.addWidget(mais_guia)
        h.addStretch(1)
        self.centralWidget().layout().insertWidget(1, fila)

        self.paginas = QLabel()
        self.aviso = QLabel()
        self.guardado = QLabel()
        self.zoom = QSlider(Qt.Orientation.Horizontal)
        self.zoom.setRange(50, 200)
        self.zoom.setFixedWidth(130)
        self.zoom.setToolTip("Zoom (Ctrl + roda do mouse)")
        self.pct = QLabel("100%")
        self.zoom.valueChanged.connect(self._zoom)
        self.zoom.setValue(110)
        barra = self.statusBar()
        barra.addWidget(self.paginas)
        barra.addWidget(self.aviso, 1)
        barra.addPermanentWidget(self.guardado)
        barra.addPermanentWidget(self.zoom)
        barra.addPermanentWidget(self.pct)
        self.setStyleSheet(faixa.folha_de_estilo())

    def _menu(self, icone, dica, itens):
        b = QToolButton()
        b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setToolTip(dica)
        b.setMinimumSize(30, 29)
        if icone in faixa.DESENHOS:
            b.setIcon(faixa.icone(icone))
            b.setProperty("icone", icone)
            b.setIconSize(self.cor.iconSize())
        else:
            b.setText(icone)
        menu = QMenu(b)
        for x in itens:
            menu.addAction(*x) if x else menu.addSeparator()
        b.setMenu(menu)
        return b

    @staticmethod
    def _ao_lado(botoes, resto):
        fora = faixa.linhas(botoes)
        fora.itemAt(0).layout().insertLayout(len(botoes), resto)
        return fora

    # ---- documento
    def carregar(self, caminho=None, recuperado=None):
        """Abre na guia atual. recuperado = (original,) quando caminho é uma cópia deixada por uma queda."""
        doc = self._ler(caminho)
        if doc is None:
            return False
        self._por(doc, caminho, recuperado)
        return True

    def _ler(self, caminho):
        try:
            return dx.Documento(caminho)
        except dx.ErroDocumento as e:
            QMessageBox.warning(self, "JustiEditor", str(e))
            return None

    def _por(self, doc, caminho, recuperado):
        if recuperado:
            doc.caminho = Path(recuperado[0]) if recuperado[0] else None
            doc._mtime = None                       # só o Salvar do usuário passa por cima do arquivo
        self.guia.doc = doc
        self.recado(self.guia, "")
        self.mesa.mostrar(doc)
        self.guia.folha = self.mesa.folha
        self.auto.usar(doc)
        if recuperado:
            doc.texto.setModified(True)
            self.auto.gravar()
        elif caminho:
            preferencias.lembrar(caminho, doc.texto.pageCount())
        doc.texto.modificationChanged.connect(self._titulo)
        doc.texto.contentsChanged.connect(self.atualizar)
        self._situacao()

    def _situacao(self):
        """Barra de baixo, título e botões de acordo com a guia que está na tela."""
        self.guardado.setText(self.guia.recado)
        self.aviso.setText("Este arquivo tem %s. Fica preservado, mas a tela pode mostrar diferente do Word."
                           % ", ".join(sorted(self.doc.limitacoes)) if self.doc.limitacoes else "")
        self._titulo()
        self.atualizar()

    def recado(self, guia, texto):
        guia.recado = texto
        if guia is self.guia:
            self.guardado.setText(texto)
            self._titulo()

    @staticmethod
    def _nome(guia):
        return guia.doc.caminho.name if guia.doc.caminho else "Sem título"

    def _titulo(self, *_):
        for i, g in enumerate(self.guias):
            if g.doc is not None:
                self.barra.setTabText(i, ("● " if g.doc.texto.isModified() else "") + self._nome(g).replace("&", "&&"))
                self.barra.setTabToolTip(i, str(g.doc.caminho or "Peça ainda sem nome") + (
                    "\nTem mudança ainda não salva" if g.doc.texto.isModified() else ""))
        if self.doc is not None:
            self.setWindowTitle("%s[*] - JustiEditor" % self._nome(self.guia))
            self.setWindowModified(self.doc.texto.isModified())
            self.ver_original.setEnabled(self.doc.original is not None)

    # ---- guias
    def _da_barra(self, i):
        return next(g for g in self.guias if g.numero == self.barra.tabData(i))

    def _arrastada(self, *_):
        self.guias = [self._da_barra(i) for i in range(self.barra.count())]

    def _mostrar(self, guia):
        """Põe na tela a peça de outra guia, com o cursor e a rolagem de onde estava."""
        if guia is self.guia:
            return
        self.guia.rolagem = self.mesa.verticalScrollBar().value()
        self.guia = guia
        i = self.guias.index(guia)
        if self.barra.currentIndex() != i:
            self.barra.setCurrentIndex(i)
        if guia.folha is not None:
            self.mesa.trocar(guia.folha)
            self.mesa.verticalScrollBar().setValue(guia.rolagem)
            self._situacao()
            self.mesa.setFocus()
            guia.folha.setFocus()

    def abrir_em_guia(self, caminho=None, recuperado=None):
        """Abre numa guia nova. Peça que já está aberta só vem para a frente."""
        nome = recuperado[0] if recuperado else caminho
        aberta = next((g for g in self.guias if g.doc is not None and _mesmo(g.doc.caminho, nome)), None)
        if aberta is not None and not (recuperado and not aberta.doc.texto.isModified()):
            self._mostrar(aberta)
            return True
        doc = self._ler(caminho)
        if doc is None:
            return False
        d = self.doc
        if aberta is not None:                      # a cópia recuperada entra no lugar da peça já aberta
            self._mostrar(aberta)
        elif caminho is None or d.caminho or d.texto.isModified() or d.texto.characterCount() > 1:
            g = Guia(self)
            self.guias.append(g)
            self.barra.blockSignals(True)
            self.barra.setTabData(self.barra.addTab(""), g.numero)
            self.barra.blockSignals(False)
            self._mostrar(g)
        self._por(doc, caminho, recuperado)
        return True

    def _andar_guia(self, passo):
        self._mostrar(self.guias[(self.guias.index(self.guia) + passo) % len(self.guias)])

    def fechar_guia(self, i):
        g = self.guias[i]
        if not self.pode_fechar([g]):
            return
        if len(self.guias) == 1:
            self.carregar()
            return
        i = self.guias.index(g)
        if g is self.guia:
            self._mostrar(self.guias[i + 1 if i + 1 < len(self.guias) else i - 1])
        g.auto.encerrar()
        self.guias.pop(i)
        self.barra.blockSignals(True)               # a guia da tela já é outra, só a barra encolhe
        self.barra.removeTab(i)
        self.barra.setCurrentIndex(self.guias.index(self.guia))
        self.barra.blockSignals(False)
        self._titulo()

    def abrir_original(self):
        """A cópia guardada abre sem nome, para nunca ser gravada por engano no lugar da peça."""
        if self.doc.original is not None and self.doc.original.exists():
            if self.abrir_em_guia(self.doc.original, (None,)):
                self.doc.texto.setModified(False)
                self.auto.limpar()
                self.recado(self.guia, "Peça como estava antes das mudanças")

    def receber(self, arquivos):
        """Alguém tentou abrir outro JustiEditor: os arquivos vêm para cá."""
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()
        self.fila += arquivos or [None]
        self._atender_fila()

    def _atender_fila(self):
        if QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None:
            if self.fila:                           # trocar de peça por baixo de uma janela aberta misturaria as duas
                QTimer.singleShot(400, self._atender_fila)
            return
        while self.fila:
            x = self.fila.pop(0)
            vazia = next((g for g in self.guias if g.doc is not None and not g.doc.caminho
                          and not g.doc.texto.isModified() and g.doc.texto.characterCount() <= 1), None)
            if x is None and vazia is not None:
                self._mostrar(vazia)
                self._sair_recentes()
            elif self.abrir_em_guia(x):
                self._sair_recentes()

    def pode_fechar(self, guias=None):
        """Pergunta uma vez só. Salvar grava todas as que têm mudança."""
        sujas = [g for g in (guias or self.guias) if g.doc is not None and g.doc.texto.isModified()]
        if not sujas:
            return True
        uma = len(sujas) == 1
        cx = QMessageBox(QMessageBox.Icon.Question, "JustiEditor",
                         "Deseja salvar as mudanças em \"%s\"?" % self._nome(sujas[0]) if uma else
                         "%d peças têm mudanças que ainda não foram salvas. Deseja salvar todas?" % len(sujas), parent=self)
        cx.setTextFormat(Qt.TextFormat.PlainText)
        if not uma:
            cx.setInformativeText("\n".join("• " + self._nome(g) for g in sujas[:12]) +
                                  ("\n• e mais %d" % (len(sujas) - 12) if len(sujas) > 12 else ""))
        s = cx.addButton("Salvar" if uma else "Salvar todas", QMessageBox.ButtonRole.AcceptRole)
        n = cx.addButton("Não salvar", QMessageBox.ButtonRole.DestructiveRole)
        x = cx.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        cx.setDefaultButton(s)
        cx.setEscapeButton(x)
        cx.exec()
        if cx.clickedButton() is not s:
            return cx.clickedButton() is n
        for g in sujas:
            if g.doc.texto.isModified():            # pode ter sido salva sozinha com a pergunta aberta
                self._mostrar(g)
                if not self.salvar():
                    return False                    # desistiu ou não deu para gravar: nada fecha
        return True

    def encerrar(self):
        canal = getattr(QApplication.instance(), "canal", None)
        if canal is not None:
            canal.close()                           # quem abrir agora espera este sair e abre o seu
        for g in self.guias:
            g.auto.encerrar()

    def novo(self):
        self.abrir_em_guia()

    def _pasta(self):
        return self.doc.caminho.parent if self.doc and self.doc.caminho else Path.home()

    def abrir(self, pasta=None):
        nomes, _ = QFileDialog.getOpenFileNames(self, "Abrir", pasta or str(self._pasta()), "Documento do Word (*.docx *.DOCX)")
        for nome in nomes:
            if self.abrir_em_guia(nome):
                self._sair_recentes()

    def salvar(self):
        return self._gravar(self.doc.caminho) if self.doc.caminho else self.salvar_como()

    def _escolher(self, titulo, ext, filtro):
        atual = self.doc.caminho
        sugestao = atual.with_suffix(ext) if atual else self._pasta() / ("Peça" + ext)
        nome, _ = QFileDialog.getSaveFileName(self, titulo, str(sugestao), filtro)
        if not nome:
            return None
        if nome.lower().endswith(ext):
            return Path(nome)
        destino = Path(nome + ext)
        if destino.exists() and QMessageBox.question(
                self, "JustiEditor", "%s já existe. Substituir?" % destino.name) != QMessageBox.StandardButton.Yes:
            return None
        return destino

    def salvar_como(self):
        destino = self._escolher("Salvar como", ".docx", "Documento do Word (*.docx)")
        return self._gravar(destino) if destino else False

    def _gravar(self, destino):
        if any(g is not self.guia and g.doc is not None and _mesmo(g.doc.caminho, destino) for g in self.guias):
            QMessageBox.warning(self, "JustiEditor", "Este arquivo está aberto em outra guia. Feche a outra guia ou "
                                                     "escolha outro nome.")
            return False
        try:
            self.doc.salvar(destino)
        except OSError as e:
            QMessageBox.warning(self, "JustiEditor", "Não consegui salvar. Se o arquivo está aberto no Word, "
                                                     "feche lá e tente de novo.\n\n%s" % e)
            return False
        preferencias.lembrar(destino, self.doc.texto.pageCount())
        self.auto.limpar()
        self.auto.revisao = self.doc.texto.revision()
        self.recado(self.guia, "")
        self.statusBar().showMessage("Salvo em %s" % destino, 5000)
        return True

    def gerar_pdf(self):
        destino = self._escolher("Salvar em PDF", ".pdf", "PDF (*.pdf)")
        if not destino:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        erro = None
        self.mesa.realce.usar(None)                 # os sublinhados do corretor não vão para o PDF
        try:
            pdf.salvar_pdf(self.doc, destino)
        except PermissionError:
            erro = "Não consegui gravar o PDF. Se ele está aberto em outro programa, feche e tente de novo."
        except (OSError, dx.ErroDocumento) as e:
            erro = str(e)
        finally:
            self.mesa.realce.usar(self.doc.texto)
            QApplication.restoreOverrideCursor()
        if erro:
            QMessageBox.warning(self, "JustiEditor", erro)
            return
        self.statusBar().showMessage("PDF salvo em %s" % destino, 5000)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(destino)))

    def _corretor(self):
        self.mesa.realce.ligado = self.corrigir.isChecked()
        self.mesa.realce.usar(self.doc.texto)

    def oferecer_recuperacao(self):
        """Se a última sessão caiu, oferece o que não chegou a ser salvo."""
        for base, original, hora in autosalvar.pendentes():
            cx = QMessageBox(QMessageBox.Icon.Question, "JustiEditor",
                             "O JustiEditor fechou sem salvar \"%s\".\nHá uma cópia de %s. Quer recuperar?" % (
                                 Path(original).name if original else "Peça sem título",
                                 datetime.fromtimestamp(hora).strftime("%d/%m às %H:%M")), parent=self)
            sim = cx.addButton("Recuperar", QMessageBox.ButtonRole.AcceptRole)
            nao = cx.addButton("Descartar cópia", QMessageBox.ButtonRole.DestructiveRole)
            depois = cx.addButton("Depois", QMessageBox.ButtonRole.RejectRole)
            cx.setDefaultButton(sim)
            cx.setEscapeButton(depois)
            cx.exec()
            if cx.clickedButton() is nao:
                autosalvar.apagar(base)
            elif cx.clickedButton() is sim and self.abrir_em_guia(base.with_suffix(".docx"), (original,)):
                if self.auto.base.with_suffix(".docx").exists():
                    autosalvar.apagar(base)         # já está guardada na sessão nova

    # ---- formatação
    def _historico(self, qual):
        c = self.mesa.cursor_texto()
        getattr(self.doc.texto, qual)(c)
        self.mesa.usar(c)

    def _mesclar(self, f):
        self.mesa.aplicar(lambda c: c.mergeCharFormat(f))

    def _negrito(self):
        f = QTextCharFormat()
        f.setFontWeight(QFont.Weight.Bold if self.negrito.isChecked() else QFont.Weight.Normal)
        self._mesclar(f)

    def _italico(self):
        f = QTextCharFormat()
        f.setFontItalic(self.italico.isChecked())
        self._mesclar(f)

    def _sublinhado(self):
        f = QTextCharFormat()
        f.setFontUnderline(self.sublinhado.isChecked())
        self._mesclar(f)

    def _riscado(self):
        f = QTextCharFormat()
        f.setFontStrikeOut(self.riscado.isChecked())
        self._mesclar(f)

    def _fonte(self, nome):
        if nome in QFontDatabase.families() or nome == dx.FONTE:
            f = QTextCharFormat()
            f.setFontFamilies([nome])
            self._mesclar(f)
        else:
            self.atualizar()

    def _cor(self, cor):
        f = QTextCharFormat()
        f.setForeground(QColor("#" + cor))
        self._mesclar(f)

    def _realce(self, cor):
        f = QTextCharFormat()
        f.setBackground(QColor("#" + cor) if cor else QBrush(Qt.BrushStyle.NoBrush))
        self._mesclar(f)

    def _passo(self, sentido):
        """Próximo tamanho da lista, para cima ou para baixo."""
        tam = [float(self.tamanho.itemText(i)) for i in range(self.tamanho.count())]
        atual = dx.ler_formato_texto(self.mesa.cursor_texto().charFormat())["sz"] / 2
        opcoes = [x for x in tam if x > atual] if sentido > 0 else [x for x in reversed(tam) if x < atual]
        if opcoes:
            self._tamanho("%g" % opcoes[0])

    def _imagem(self):
        nomes, _ = QFileDialog.getOpenFileNames(self, "Inserir imagem", str(self._pasta()), imagem.FILTRO)
        for n in nomes:
            self.mesa.por_imagem(n)

    def _trocar_imagem(self):
        fig = self.mesa.figura()
        nome, _ = QFileDialog.getOpenFileName(self, "Trocar imagem", str(self._pasta()), imagem.FILTRO)
        if not nome or not fig:
            return
        img, erro = imagem.ler(nome)
        if img.isNull():
            QMessageBox.warning(self, "JustiEditor", "Não consegui abrir a imagem. %s" % erro)
            return
        self.mesa.refazer_figura(img, fig[1].width())

    def _tamanho(self, texto):
        f = QTextCharFormat()
        f.setFontPointSize(float(texto))
        self._mesclar(f)

    def _alinhar(self, nome):
        def aplicar(c):
            f = QTextBlockFormat()
            f.setAlignment(dx.ALINHA[nome])
            c.mergeBlockFormat(f)
        self.mesa.aplicar(aplicar)

    def _zoom(self, v):
        self.pct.setText("%d%%" % v)
        self.mesa.resetTransform()
        self.mesa.scale(v / 100, v / 100)
        if self.doc:
            self.mesa.marcar_figura()

    def atualizar(self):
        c = self.mesa.cursor_texto()
        d = dx.ler_formato_texto(c.charFormat())
        self.negrito.setChecked(d["b"])
        self.italico.setChecked(d["i"])
        self.sublinhado.setChecked(d["u"])
        self.riscado.setChecked(d["strike"])
        if not self.fonte.hasFocus():
            self.fonte.setEditText(d["fonte"])
        self._aba_tabela()
        self._aba_imagem()
        rotulos = [x[0] for x in self.doc.rotulos().values()]
        if rotulos != self.mesa.marca_listas:       # mudou número em outra parte da folha
            self.mesa.marca_listas = rotulos
            self.mesa.folha.update()
        self.tamanho.setCurrentIndex(self.tamanho.findText("%g" % (d["sz"] / 2)))
        self.alinhar[dx.ler_formato_paragrafo(c.blockFormat())["jc"]].setChecked(True)
        total = max(1, self.doc.texto.pageCount())
        y = self.doc.texto.documentLayout().blockBoundingRect(c.block()).y()
        linha = c.block().layout().lineForTextPosition(c.positionInBlock())
        if linha.isValid():
            y += linha.y()
        self.paginas.setText("Página %d de %d" % (min(total, int(y // dx.px(self.doc.altura)) + 1), total))

    def mudar_tema(self, escuro):
        aplicar_tema(escuro)
        faixa.vestir(self)
        self.mesa.setBackgroundBrush(faixa.mesa())
        self.mesa.folha.update()
        preferencias.mudar(tema="escuro" if escuro else "claro")

    def abrir_recente(self, caminho):
        if not os.path.exists(caminho):
            QMessageBox.warning(self, "JustiEditor", "Não achei este arquivo. Ele pode ter mudado de lugar ou de nome."
                                                     "\n\n%s" % caminho)
        elif self.abrir_em_guia(caminho):
            self._sair_recentes()

    def _recentes(self, ligado):
        """Troca a folha pela tela Recentes, e o contrário."""
        self.faixa.pilha.setVisible(not ligado)
        self.mesa.setVisible(not ligado)
        self.recentes.setVisible(ligado)
        if ligado:
            self.busca.hide()
            self.recentes.encher()
            self.recentes.filtro.setFocus()
        else:
            self.mesa.setFocus()
            self.mesa.folha.setFocus()

    def _sair_recentes(self):
        if self.faixa.atual() == "Recentes":
            self.faixa.abrir(self.aba_volta if not self.faixa.abas[self.aba_volta].isHidden() else "Início")

    # ---- IA
    def formalizar(self, tudo=False, so_corrigir=False):
        if not ia.ler()["chave"] and telas_ia.ConfigurarIA(self).exec() != QDialog.DialogCode.Accepted:
            return
        if not ia.ler()["chave"]:
            return
        lista, motivo = self.mesa.formalizaveis(tudo, so_corrigir)
        if not lista:
            QMessageBox.information(self, "JustiEditor", motivo or "Não há texto para a IA revisar aqui. Ponha o cursor "
                                    "num parágrafo ou selecione o trecho.")
            return
        j, guia = telas_ia.Formalizar(self, lista, so_corrigir), self.guia
        if j.exec() == QDialog.DialogCode.Accepted and self.guia is guia:
            novos = j.escolhidos()
            self.mesa.reescrever(novos)
            self.statusBar().showMessage("A IA mudou %d %s. Ctrl+Z desfaz." % (
                len(novos), "parágrafo" if len(novos) == 1 else "parágrafos"), 8000)

    def tornar_padrao(self):
        try:
            texto = registro.registrar()
        except (OSError, subprocess.CalledProcessError) as e:
            QMessageBox.warning(self, "JustiEditor", "Não consegui registrar o programa:\n%s" % e)
            return
        QMessageBox.information(self, "JustiEditor", texto)

    def _aba_tabela(self):
        c = self.mesa.cursor_texto()
        t = c.currentTable()
        self.faixa.contexto("Tabela", t is not None)
        if t is not None:
            x = t.cellAt(c)
            self.larg_col.blockSignals(True)
            self.larg_col.setValue(dx.larguras(t)[x.column() + x.columnSpan() - 1] / 1440 * 2.54)
            self.larg_col.blockSignals(False)

    def _aba_imagem(self):
        """A aba Imagem só existe enquanto há uma imagem selecionada."""
        fig, aba = self.mesa.figura(), self.faixa.abas["Imagem"]
        if fig:
            self.largura.blockSignals(True)
            self.largura.setValue(fig[1].width() / dx.DPI * 2.54)
            self.largura.blockSignals(False)
            if aba.isHidden():
                self.aba_antes = self.faixa.atual()
                aba.show()
                self.faixa.abrir("Imagem")
        elif not aba.isHidden():
            if self.faixa.atual() == "Imagem":
                self.faixa.abrir(self.aba_antes or "Início")
            aba.hide()

    def closeEvent(self, e):
        if not self.pode_fechar():
            e.ignore()
            return
        self.encerrar()
        e.accept()


def aplicar_tema(escuro):
    faixa.ESCURO = bool(escuro)
    QApplication.styleHints().setColorScheme(Qt.ColorScheme.Dark if escuro else Qt.ColorScheme.Light)


def preparar(app):
    app.setApplicationName("JustiEditor")
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(ICONE)))
    app.setDesktopFileName("justieditor")
    if os.name == "nt":                             # sem isto a barra de tarefas mostra o ícone do Python
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Niehues.JustiEditor")
    tradutor = QTranslator(app)
    if tradutor.load("qtbase_pt_BR", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(tradutor)
    aplicar_tema(preferencias.ler().get("tema") == "escuro")
    dx.DPI = app.primaryScreen().logicalDotsPerInch()
    # Fontes colocadas na pasta "fontes" valem só para o JustiEditor (útil no Linux).
    for lugar in (dx.PASTA / "fontes", Path.home() / ".justieditor" / "fontes"):
        for f in sorted(lugar.glob("*.[tToO][tT][fF]")):
            QFontDatabase.addApplicationFont(str(f))
    QFont.insertSubstitutions(dx.FONTE, SUBSTITUTAS)
    dx.calibrar()


class Programa(QApplication):
    """No Mac o arquivo clicado chega por evento, e não na linha de comando."""
    janela = None

    def __init__(self, args):
        super().__init__(args)
        self.pedidos = []

    def event(self, e):
        if e.type() == QEvent.Type.FileOpen and e.file():
            if self.janela is None:
                self.pedidos.append(e.file())
            else:
                self.janela.receber([e.file()])
            return True
        return super().event(e)


def ambiente():
    """Acertos do programa empacotado no Linux e no Mac."""
    if not getattr(sys, "frozen", False) or os.name == "nt":
        return
    antes = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
    if antes is None:                               # senão o LibreOffice e o navegador abrem com as nossas bibliotecas
        os.environ.pop("LD_LIBRARY_PATH", None)
    else:
        os.environ["LD_LIBRARY_PATH"] = antes
    if "SSL_CERT_FILE" not in os.environ:
        import certifi
        os.environ["SSL_CERT_FILE"] = certifi.where()


def main():
    ambiente()
    if sys.argv[1:2] == ["--versao"]:
        print(NOME_VERSAO, flush=True)
        return 0
    app = Programa(sys.argv)
    arquivos = [os.path.abspath(x) for x in sys.argv[1:] if not x.startswith("-")]
    while True:
        como, trava = unico.entrar(arquivos)
        if como == "entregue":
            return 0
        if como == "primeiro":
            break
        r = QMessageBox.warning(None, "JustiEditor", "O JustiEditor já está aberto, mas não respondeu. Ele pode estar "
                                "gerando um PDF.\n\nTentar de novo?",
                                QMessageBox.StandardButton.Retry | QMessageBox.StandardButton.Cancel)
        if r != QMessageBox.StandardButton.Retry:
            return 0
    preparar(app)
    j = Janela()
    app.trava, app.canal = trava, unico.atender(app, j.receber)
    app.processEvents()
    if not j.carregar():
        return 1
    for x in app.pedidos + arquivos:
        j.abrir_em_guia(x)
    app.janela = j
    j.showMaximized()
    j.atualizacao.ligar()
    j.oferecer_recuperacao()
    if dx.FONTE not in QFontDatabase.families():
        j.aviso.setText("Bookman Old Style não está instalada. O arquivo sai certo, mas a paginação aqui pode variar.")
    codigo = app.exec()
    if trava is not None:
        trava.unlock()
    return codigo


if __name__ == "__main__":
    codigo = main()
    # Neste ponto tudo já foi salvo. Sair direto evita que o Python desmonte a tela enquanto
    # o dicionário ainda carrega, quando alguém abre e fecha o programa em seguida.
    os._exit(codigo)
