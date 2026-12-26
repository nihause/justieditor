# -*- coding: utf-8 -*-
"""Leitura de imagens de fora e janela de recorte."""
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter, QPen
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

FILTRO = "Imagens (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.PNG *.JPG *.JPEG)"
EXTENSOES = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp")
MAIOR_LADO = 2400       # foto de celular é reduzida, para a peça não ficar pesada demais


def ler(caminho):
    """Abre a imagem já na posição certa (foto de celular guarda o giro à parte)."""
    r = QImageReader(str(caminho))
    r.setAutoTransform(True)
    r.setDecideFormatFromContent(True)
    img = r.read()
    return img, (r.errorString() if img.isNull() else "")


def codificar(img, foto=False):
    """(imagem, bytes, extensão). Foto vira JPEG, print de tela e desenho ficam em PNG."""
    if max(img.width(), img.height()) > MAIOR_LADO:
        img = img.scaled(QSize(MAIOR_LADO, MAIOR_LADO), Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    dados = QByteArray()
    buf = QBuffer(dados)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    ext = "jpeg" if foto and not img.hasAlphaChannel() else "png"
    img.save(buf, "JPG" if ext == "jpeg" else "PNG", 92 if ext == "jpeg" else -1)
    return img, bytes(dados), ext


class _Area(QWidget):
    def __init__(self, img):
        super().__init__()
        self.img = img
        t = img.size().scaled(QSize(760, 480), Qt.AspectRatioMode.KeepAspectRatio)
        if t.width() > img.width() * 2:
            t = img.size() * 2
        self.setFixedSize(t.expandedTo(QSize(20, 20)))
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.sel, self.de = QRectF(self.rect()), None

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("white"))
        p.drawImage(self.rect(), self.img)
        s, r = self.sel, QRectF(self.rect())
        sombra = QColor(20, 30, 50, 130)
        for x in (QRectF(0, 0, r.width(), s.top()), QRectF(0, s.bottom(), r.width(), r.height() - s.bottom()),
                  QRectF(0, s.top(), s.left(), s.height()),
                  QRectF(s.right(), s.top(), r.width() - s.right(), s.height())):
            p.fillRect(x, sombra)
        p.setPen(QPen(QColor("#1d5fd1"), 2))
        p.drawRect(s.adjusted(1, 1, -1, -1))

    def mousePressEvent(self, e):
        self.de = e.position()

    def mouseMoveEvent(self, e):
        if self.de is not None:
            self.sel = QRectF(self.de, e.position()).normalized().intersected(QRectF(self.rect()))
            self.update()

    def mouseReleaseEvent(self, _):
        self.de = None
        if self.sel.width() < 8 or self.sel.height() < 8:
            self.sel = QRectF(self.rect())
            self.update()


class Recorte(QDialog):
    def __init__(self, img, pai=None):
        super().__init__(pai)
        self.setWindowTitle("Recortar imagem")
        self.area = _Area(img)
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Arraste o mouse sobre a parte que quer manter."))
        v.addWidget(self.area, 0, Qt.AlignmentFlag.AlignCenter)
        h = QHBoxLayout()
        h.addStretch(1)
        nao, sim = QPushButton("Cancelar"), QPushButton("Recortar")
        sim.setDefault(True)
        nao.clicked.connect(self.reject)
        sim.clicked.connect(self.accept)
        h.addWidget(nao)
        h.addWidget(sim)
        v.addLayout(h)

    def resultado(self):
        k = self.area.img.width() / self.area.width()
        s = self.area.sel
        return self.area.img.copy(QRectF(s.topLeft() * k, s.size() * k).toAlignedRect()
                                  .intersected(self.area.img.rect()))
