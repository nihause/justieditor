# -*- coding: utf-8 -*-
"""Barra de localizar e substituir."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor, QTextDocument
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget


class Barra(QWidget):
    def __init__(self, mesa):
        super().__init__()
        self.mesa = mesa
        self.achar, self.trocar = QLineEdit(), QLineEdit()
        self.achar.setPlaceholderText("Localizar")
        self.trocar.setPlaceholderText("Substituir por")
        self.caixa = QCheckBox("Diferenciar maiúsculas")
        self.inteira = QCheckBox("Palavra inteira")
        self.info = QLabel()
        self.info.setMinimumWidth(105)
        linha = QHBoxLayout(self)
        linha.setContentsMargins(10, 6, 10, 6)
        for w in (self.achar, self._botao("Anterior", lambda: self.ir(True)), self._botao("Próximo", self.ir),
                  self.trocar, self._botao("Substituir", self.substituir),
                  self._botao("Substituir todos", self.substituir_todos), self.caixa, self.inteira,
                  self.info):
            linha.addWidget(w, 1 if isinstance(w, QLineEdit) else 0)
        linha.addWidget(self._botao("Fechar", self.fechar))
        self.achar.returnPressed.connect(self.ir)
        self.trocar.returnPressed.connect(self.substituir)
        self.achar.textChanged.connect(self._digitou)
        self.caixa.toggled.connect(self._contar)
        self.inteira.toggled.connect(self._contar)
        self.hide()

    def _botao(self, texto, funcao):
        b = QPushButton(texto)
        b.setAutoDefault(False)
        b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        b.clicked.connect(lambda *_: funcao())
        return b

    @property
    def doc(self):
        return self.mesa.folha.doc.texto

    def abrir(self, trocar=False):
        sel = self.mesa.cursor_texto().selectedText()
        if sel and "\u2029" not in sel and "\ufffc" not in sel and len(sel) < 200:
            self.achar.setText(sel)
        self.show()
        alvo = self.trocar if trocar and self.achar.text() else self.achar
        alvo.setFocus()
        alvo.selectAll()
        self._contar()

    def fechar(self):
        self.hide()
        self.mesa.folha.setFocus()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.fechar()
        else:
            super().keyPressEvent(e)

    def _opcoes(self, tras=False):
        o = QTextDocument.FindFlag(0)
        if self.caixa.isChecked():
            o |= QTextDocument.FindFlag.FindCaseSensitively
        if self.inteira.isChecked():
            o |= QTextDocument.FindFlag.FindWholeWords
        if tras:
            o |= QTextDocument.FindFlag.FindBackward
        return o

    def _todos(self):
        """Percorre as ocorrências; quem usa pode trocar o texto de cada uma."""
        t = self.achar.text()
        c = QTextCursor(self.doc)
        while t:
            c = self.doc.find(t, c, self._opcoes())
            if c.isNull():
                return
            yield c

    def _contar(self, *_):
        n = sum(1 for _ in self._todos())
        self.info.setText("" if not self.achar.text() else
                          "Nada encontrado" if not n else "%d encontrado%s" % (n, "s" if n > 1 else ""))
        return n

    def _digitou(self):
        """Busca enquanto digita, a partir do começo da seleção atual."""
        if self._contar():
            c = self.mesa.cursor_texto()
            c.setPosition(c.selectionStart())
            self._achar(c, False)

    def _achar(self, de, tras):
        t = self.achar.text()
        c = self.doc.find(t, de, self._opcoes(tras))
        if c.isNull():                              # chegou ao fim: recomeça do outro lado
            de = QTextCursor(self.doc)
            if tras:
                de.movePosition(QTextCursor.MoveOperation.End)
            c = self.doc.find(t, de, self._opcoes(tras))
        if not c.isNull():
            self.mesa.usar(c, foco=False)
        return not c.isNull()

    def ir(self, tras=False):
        if self.achar.text():
            self._contar()
            self._achar(self.mesa.cursor_texto(), tras)

    @staticmethod
    def _trocar(c, novo):
        """Troca a seleção mantendo a formatação da primeira letra."""
        p = QTextCursor(c)
        p.setPosition(c.selectionStart() + 1)
        c.insertText(novo, p.charFormat())

    def substituir(self):
        t = self.achar.text()
        if not t:
            return
        c = self.mesa.cursor_texto()
        sel = c.selectedText().replace("\xa0", " ")
        if sel == t or (not self.caixa.isChecked() and sel.lower() == t.lower()):
            self._trocar(c, self.trocar.text())
            self.mesa.usar(c, foco=False)
        self._contar()
        self._achar(self.mesa.cursor_texto(), False)

    def substituir_todos(self):
        n = 0
        grupo = QTextCursor(self.doc)
        grupo.beginEditBlock()                      # um Desfazer volta tudo
        try:
            for c in self._todos():
                self._trocar(c, self.trocar.text())
                n += 1
        finally:
            grupo.endEditBlock()
        self._contar()
        self.info.setText("%d substituído%s" % (n, "" if n == 1 else "s"))
        self.mesa.mudou.emit()
