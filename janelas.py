# -*- coding: utf-8 -*-
"""Janelas de apoio: Sobre, seletor de tabela e a chave de tema."""
from PySide6.QtCore import (Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, Signal)
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QDialog, QLabel, QPushButton, QVBoxLayout, QWidget


class ChaveTema(QAbstractButton):
    """Chave deslizante: sol no claro, lua no escuro."""

    def __init__(self, escuro):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(escuro)
        self.setFixedSize(52, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip("Tema claro ou escuro")
        self._pos = 1.0 if escuro else 0.0
        self.anim = QPropertyAnimation(self, b"pos_", self)
        self.anim.setDuration(180)
        self.anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.toggled.connect(self._andar)

    def _andar(self, on):
        self.anim.stop()
        self.anim.setStartValue(self._pos)
        self.anim.setEndValue(1.0 if on else 0.0)
        self.anim.start()

    def _ler(self):
        return self._pos

    def _por(self, v):
        self._pos = v
        self.update()

    pos_ = Property(float, _ler, _por)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        k = self._pos
        a, b = QColor("#dbe7fb"), QColor("#2b3a57")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(*(int(x + (y - x) * k) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3]))))
        p.drawRoundedRect(QRectF(0, 0, 52, 26), 13, 13)
        c = QPointF(13 + 26 * k, 13)
        p.setBrush(QColor("#ffffff") if k < 0.5 else QColor("#101828"))
        p.drawEllipse(c, 10.5, 10.5)
        if k < 0.5:
            p.setBrush(QColor("#f08a12"))
            p.drawEllipse(c, 3.6, 3.6)
            p.setPen(QPen(QColor("#f08a12"), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (.7, .7), (-.7, .7), (.7, -.7), (-.7, -.7)):
                p.drawLine(c + QPointF(dx, dy) * 5.6, c + QPointF(dx, dy) * 7.4)
        else:
            lua, corte = QPainterPath(), QPainterPath()
            lua.addEllipse(c, 6.2, 6.2)
            corte.addEllipse(c + QPointF(3.2, -2.4), 5.4, 5.4)
            p.setBrush(QColor("#ffd479"))
            p.drawPath(lua.subtracted(corte))


class Grade(QWidget):
    """Quadradinhos para escolher o tamanho da tabela passando o mouse."""
    escolheu = Signal(int, int)

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setFixedSize(10 * 22 + 12, 8 * 22 + 34)
        self.n = (0, 0)

    def _em(self, e):
        return (max(1, min(8, int((e.position().y() - 6) // 22) + 1)),
                max(1, min(10, int((e.position().x() - 6) // 22) + 1)))

    def mouseMoveEvent(self, e):
        self.n = self._em(e)
        self.update()

    def leaveEvent(self, _):
        self.n = (0, 0)
        self.update()

    def mouseReleaseEvent(self, e):
        self.escolheu.emit(*self._em(e))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i in range(8):
            for j in range(10):
                on = i < self.n[0] and j < self.n[1]
                p.setPen(QPen(QColor("#1d5fd1" if on else "#a9b5c6"), 1))
                p.setBrush(QColor(29, 95, 209, 90) if on else Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(QRectF(6 + j * 22 + .5, 6 + i * 22 + .5, 18, 18), 3, 3)
        p.setPen(self.palette().windowText().color())
        p.drawText(QRectF(0, 8 * 22 + 8, self.width(), 22), Qt.AlignmentFlag.AlignCenter,
                   "%d linhas por %d colunas" % self.n if self.n[0] else "Escolha o tamanho")


class Sobre(QDialog):
    def __init__(self, pai, versao, icone):
        super().__init__(pai)
        self.setWindowTitle("Sobre o JustiEditor")
        self.setFixedWidth(400)
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 26, 28, 20)
        v.setSpacing(6)
        marca = QLabel()
        marca.setPixmap(QIcon(str(icone)).pixmap(QSize(84, 84)))
        v.addWidget(marca, 0, Qt.AlignmentFlag.AlignHCenter)
        for texto, nome in (("JustiEditor", "sobre_nome"), ("Versão " + versao, "sobre_fraco"),
                            ("Editor de peças jurídicas", ""), ("Rodrigo Niehues Chagas", "sobre_autor"),
                            ('<a href="https://rodsoft.com.br" style="color:#3f82f0">rodsoft.com.br</a>', ""),
                            ("Corretor com o dicionário livre VERO, de Raimundo Santos Moura. Feito com Python e Qt.",
                             "sobre_fraco")):
            r = QLabel(texto)
            r.setObjectName(nome)
            r.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            r.setWordWrap(True)
            r.setOpenExternalLinks(True)
            v.addWidget(r)
        v.addSpacing(8)
        b = QPushButton("Fechar")
        b.clicked.connect(self.accept)
        v.addWidget(b, 0, Qt.AlignmentFlag.AlignHCenter)
