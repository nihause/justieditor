# -*- coding: utf-8 -*-
"""Visual do JustiEditor: ícones, cores da tela e a faixa de abas no topo."""
import re
from pathlib import Path

from PySide6.QtCore import QByteArray, QObject, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QButtonGroup, QColorDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu,
                               QStackedWidget, QToolButton, QVBoxLayout, QWidget, QWidgetAction)

AZUL, TINTA = "#1d5fd1", "#33415c"

_LUPA = "M15.5 15.5 21 21 M10.5 4a6.5 6.5 0 1 0 0 13a6.5 6.5 0 0 0 0-13"
DESENHOS = {
    "novo": "M6 3h8l4 4v14H6z M14 3v4h4",
    "abrir": "M3 19V5h6l2 3h10v11z",
    "salvar": "M4 4h13l3 3v13H4z M8 4v5h7V4 M8 20v-6h8v6",
    "como": "M20 10V7l-3-3H4v16h6 M8 4v5h7V4 M13 21l1-3 6-6 2 2-6 6z",
    "pdf": "M6 3h8l4 4v14H6z M12 9v8 M9 14l3 3 3-3",
    "desfazer": "M4 9h10a5 5 0 0 1 0 10H9 M8 5 4 9l4 4",
    "refazer": "M20 9H10a5 5 0 0 0 0 10h5 M16 5l4 4-4 4",
    "recortar": "M7 16 17 4 M17 16 7 4 M5.5 16a2.5 2.5 0 1 0 .01 0 M18.5 16a2.5 2.5 0 1 0 .01 0",
    "copiar": "M9 8h11v13H9z M6 16H4V3h11v2",
    "colar": "M8 5H5v16h14V5h-3 M8 3h8v4H8z",
    "imagem": "M3 5h18v14H3z M3 16l5-5 5 5 3-3 5 4 M15.5 8.5h.01",
    "quebra": "M5 3v6h14V3 M5 21v-6h14v6 M3 12h3 M9 12h6 M18 12h3",
    "localizar": _LUPA,
    "substituir": "M4 8h14 M14 4l4 4-4 4 M20 16H6 M10 12l-4 4 4 4",
    "corretor": "M3 15 7 5l4 10 M4.5 12h5 M12 17l3 3 6-9",
    "girar": "M20 12a8 8 0 1 1-2.5-5.8 M20 3v4h-4",
    "cortar": "M7 2v15h15 M2 7h15v15",
    "lixo": "M4 7h16 M9 7V4h6v3 M6 7l1 14h10l1-14",
    "original": "M4 9V4h5 M20 15v5h-5 M4 4l6 6 M20 20l-6-6",
    "largura": "M3 5v14 M21 5v14 M7 12h10 M10 9l-3 3 3 3 M14 9l3 3-3 3",
    "espaco": "M11 6h10 M11 12h10 M11 18h10 M5 4v16 M3 6l2-2 2 2 M3 18l2 2 2-2",
    "recuo_mais": "M3 5h18 M11 10h10 M11 15h10 M3 20h18 M3 9l4 3.5L3 16",
    "recuo_menos": "M3 5h18 M11 10h10 M11 15h10 M3 20h18 M7 9l-4 3.5L7 16",
    "recentes": "M12 3a9 9 0 1 0 0 18a9 9 0 0 0 0-18 M12 7v5l3.5 2",
    "fixar": "M9 4h6l-1 6 3 3H7l3-3z M12 13v7",
    "fixado": "M9 4h6l-1 6 3 3H7l3-3z M12 13v7 M10.500 5v6 M12 5v7 M13.500 5v6 M9.500 12h5",
    "formalizar": "M5 19l9.500-9.500 M13 8l3 3 M17 3v4 M15 5h4 M20 11v3 M18.500 12.500h3 M8 4v3 M6.500 5.500h3 M4 18l2 2",
    "corrigir_ia": "M4 16l4-11 4 11 M5.500 12h5 M12 18l3 3 6-7",
    "peca_certa": "M13 3H6v18h6 M13 3v5h5V11 M13 3l5 5 M9 12h5 M9 15h3 M13.500 18l2.500 2.500 5-6",
    "peca_ia": "M13 3H6v18h12V8z M13 3v5h5 M9 12h6 M9 15h6 M9 18h3",
    "regras": "M4 7h10 M18 7h2 M16 5v4 M4 12h3 M11 12h9 M9 10v4 M4 17h8 M16 17h4 M14 15v4",
    "ligar_ia": "M8 8h8v8H8z M10 4v4 M14 4v4 M10 16v4 M14 16v4 M4 10h4 M4 14h4 M16 10h4 M16 14h4",
    "papel": "M6 3h9l4 4v14H6z M15 3v4h4 M9 8h3 M9 17h7",
    "atualizar": "M20 12a8 8 0 1 1-2.500-5.800 M20 3v4.500h-4.500",
    "sobre": "M12 3a9 9 0 1 0 0 18a9 9 0 0 0 0-18 M12 11v6 M12 7.5h.01",
    "padrao": "M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.500-7-4.500-7-9V6z M8.500 12l2.500 2.500 4.500-5",
    "numerada": "M10 6h11 M10 12h11 M10 18h11 M3.500 5l1.500-1v5 M3.500 14.500c0-1.500 2.500-1.500 2.500 0 0 1-2.500 1.500-2.500 3h2.500",
    "marcada": "M10 6h11 M10 12h11 M10 18h11 M5 6h.01 M5 12h.01 M5 18h.01 M4.500 6a.5.5 0 1 0 1 0a.5.5 0 1 0-1 0 M4.500 12a.5.5 0 1 0 1 0a.5.5 0 1 0-1 0 M4.500 18a.5.5 0 1 0 1 0a.5.5 0 1 0-1 0",
    "tabela": "M3 5h18v14H3z M3 10h18 M3 14.500h18 M9 5v14 M15 5v14",
    "linha_acima": "M3 12h18v8H3z M3 16h18 M12 12v8 M12 9V3 M9.500 5.500 12 3l2.500 2.500",
    "linha_abaixo": "M3 4h18v8H3z M3 8h18 M12 4v8 M12 15v6 M9.500 18.500 12 21l2.500-2.500",
    "col_esq": "M12 3h8v18h-8z M16 3v18 M12 12h8 M9 12H3 M5.500 9.500 3 12l2.500 2.500",
    "col_dir": "M4 3h8v18H4z M8 3v18 M4 12h8 M15 12h6 M18.500 9.500 21 12l-2.500 2.500",
    "tira_linha": "M3 5h18v5H3z M9 5v5 M15 5v5 M8 14l7 7 M15 14l-7 7",
    "tira_col": "M4 3h5v18H4z M4 9h5 M4 15h5 M13 8l7 7 M20 8l-7 7",
    "mesclar": "M3 5h18v14H3z M7 12h3.500 M8.500 9.500 11 12l-2.500 2.500 M17 12h-3.500 M15.500 9.500 13 12l2.500 2.500",
    "dividir": "M3 5h18v14H3z M12 5v14 M9 12H5.500 M7 10l-2 2 2 2 M15 12h3.500 M17 10l2 2-2 2",
    "bordas": "M4 4h16v16H4z M12 4v16 M4 12h16",
    "sem_bordas": "M4 4h.01 M8 4h.01 M12 4h.01 M16 4h.01 M20 4h.01 M4 8h.01 M4 12h.01 M4 16h.01 M4 20h.01 M20 8h.01 M20 12h.01 M20 16h.01 M20 20h.01 M8 20h.01 M12 20h.01 M16 20h.01 M12 8h.01 M12 12h.01 M12 16h.01 M8 12h.01 M16 12h.01",
    "cabecalho": "M3 5h18v14H3z M3 10h18 M9 10v9 M15 10v9 M6 7.500h12",
    "igualar": "M3 4v16 M12 4v16 M21 4v16 M5.500 12h4 M14.500 12h4",
    "mais_guia": "M12 6v12 M6 12h12",
    "original_guia": "M6 3h8l5 5v13H6z M14 3v5h5 M9 14h6 M9 14l2.500-2.500 M9 14l2.500 2.500",
    "left": "M4 6h16 M4 10h10 M4 14h16 M4 18h10",
    "center": "M4 6h16 M7 10h10 M4 14h16 M7 18h10",
    "right": "M4 6h16 M10 10h10 M4 14h16 M10 18h10",
    "both": "M4 6h16 M4 10h16 M4 14h16 M4 18h16",
}


def _pintar(svg, lado=24):
    pm = QPixmap(lado * 3, lado * 3)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p)
    p.end()
    pm.setDevicePixelRatio(3)
    return pm


ESCURO = False
# Cada cor do tema claro e a que fica no lugar dela no escuro.
NOITE = {"#ffffff": "#1b2333", "#26324a": "#e3e9f4", "#e6eaf1": "#2a3449", "#6b778d": "#9aa7bd",
         "#1d5fd1": "#4d8df5", "#f7f9fc": "#212b3e", "#dde3ec": "#313d55", "#7a869b": "#8f9cb3",
         "#e6eefb": "#2c3b58", "#d3e1f8": "#354768", "#dbe7fb": "#2f4470", "#9dbdf0": "#4d71b3",
         "#174fb0": "#3c78d8", "#cfd7e3": "#3b4964", "#5b6880": "#a3b0c6", "#a5afbf": "#66738b",
         "#b3bdcc": "#4a5873", "#8e9bb0": "#64748f", "#d5dce6": "#3b4964", "#33415c": "#d5deed",
         "#b4bccb": "#56627a", "#aab4c4": "#5d6a83", "#15803d": "#4ade80", "#b91c1c": "#f87171", "#b45309": "#fbbf24"}


def tom(cor):
    return NOITE.get(cor.lower(), cor) if ESCURO else cor


def folha_de_estilo():
    texto = ESTILO.replace("BRANCO", "white").replace(
        "SETA", (Path(__file__).resolve().parent / "icones" / ("seta_escura.svg" if ESCURO else "seta.svg")).as_posix()).replace(
        "FECHAR", (Path(__file__).resolve().parent / "icones" / "fechar.svg").as_posix())
    return re.sub("#[0-9a-f]{6}", lambda m: tom(m.group()), texto)


def mesa():
    return QColor("#0f1522" if ESCURO else "#e4e9f1")


def vestir(janela):
    """Troca as cores de tudo o que já está na tela."""
    for a in janela.findChildren(QObject):
        nome = a.property("icone")
        if nome and not a.property("icone_branco"):
            a.setIcon(icone(nome))
        elif isinstance(a, BotaoCor):
            a.setIcon(_icone_cor(a.tipo, "#" + a.atual))
    for a in janela.findChildren(QToolButton):      # depois das ações, que repintam os botões delas
        if a.property("icone_branco"):
            a.setIcon(icone(a.property("icone"), "#ffffff"))
    janela.setStyleSheet(folha_de_estilo())


def icone(nome, cor=TINTA):
    cor = cor if cor == "#ffffff" else tom(cor)
    base = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="%s" fill="none" stroke="%s" '
            'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>')
    i = QIcon(_pintar(base % (DESENHOS[nome], cor)))
    i.addPixmap(_pintar(base % (DESENHOS[nome], tom("#b4bccb"))), QIcon.Mode.Disabled)
    return i


def _icone_cor(tipo, cor):
    """A com a barrinha da cor (letra) ou marca-texto (realce)."""
    c = cor or "#ffffff"
    desenho = {"letra": "M7 15 12 4l5 11 M9 11h6", "realce": "M7 14 16 4l4 4-9 8H7z M5 16h5",
               "fundo": "M5 3h14v12H5z M5 9h14 M12 3v12"}[tipo]
    return QIcon(_pintar('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="%s" fill="none" '
                         'stroke="%s" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>'
                         '<rect x="4" y="18.5" width="16" height="3.5" rx="1" fill="%s" stroke="#aab4c4" '
                         'stroke-width=".5"/></svg>' % (desenho, tom(TINTA), c)))


ESTILO = """
QMainWindow, QStatusBar, #faixa, #busca { background:#ffffff; }
QWidget { color:#26324a; }
#topo { background:#ffffff; border-bottom:1px solid #e6eaf1; }
#nome { color:#6b778d; }
#aba { border:0; border-bottom:3px solid transparent; padding:9px 14px 7px 14px; font-size:13px; background:transparent; }
#aba:hover { color:#1d5fd1; }
#aba:checked { color:#1d5fd1; border-bottom-color:#f08a12; font-weight:600; }
#pagina { background:#f7f9fc; border-bottom:1px solid #dde3ec; }
#grupo { color:#7a869b; font-size:11px; }
#risco { background:#dde3ec; }
#guias { background:#f7f9fc; border-bottom:1px solid #dde3ec; }
QTabBar { background:#f7f9fc; }
QTabBar::tab { background:#f7f9fc; color:#5b6880; border:0; border-bottom:3px solid transparent; padding:7px 10px; min-width:90px; max-width:230px; }
QTabBar::tab:selected { background:#ffffff; color:#1d5fd1; border-bottom-color:#f08a12; }
QTabBar::tab:hover { color:#1d5fd1; }
QTabBar::close-button { image:url("FECHAR"); subcontrol-position:right; }
QTabBar::close-button:hover { background:#d3e1f8; border-radius:4px; }
QToolButton { border:1px solid transparent; border-radius:6px; padding:4px; background:transparent; }
QToolButton:hover { background:#e6eefb; }
QToolButton:pressed { background:#d3e1f8; }
QToolButton:checked { background:#dbe7fb; border-color:#9dbdf0; }
QToolButton::menu-indicator { image:none; }
QToolButton[popupMode="1"] { padding-right:15px; }
QToolButton::menu-button { border:0; width:14px; border-radius:6px; }
#cartao { background:#ffffff; border:1px solid #dde3ec; padding:4px 12px; }
#cartao:hover { border-color:#1d5fd1; background:#ffffff; }
#principal { background:#1d5fd1; color:BRANCO; border-radius:7px; padding:7px 14px; font-weight:600; }
#principal:hover { background:#174fb0; }
QComboBox, QLineEdit, QDoubleSpinBox, QPlainTextEdit { background:#ffffff; border:1px solid #cfd7e3; border-radius:6px; padding:4px 7px;
  selection-background-color:#1d5fd1; selection-color:BRANCO; }
QComboBox:hover, QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus { border-color:#1d5fd1; }
QComboBox::drop-down { border:0; width:20px; }
QComboBox::down-arrow, QToolButton::menu-arrow { image:url("SETA"); width:11px; height:11px; }
QPushButton { background:#ffffff; border:1px solid #cfd7e3; border-radius:6px; padding:5px 11px; }
QPushButton:hover { background:#e6eefb; border-color:#9dbdf0; }
#busca { border-bottom:1px solid #dde3ec; }
QStatusBar { border-top:1px solid #dde3ec; }
QStatusBar::item { border:0; }
QStatusBar QLabel { color:#5b6880; padding:2px 6px; }
QMenu { background:#ffffff; border:1px solid #cfd7e3; padding:5px; }
QMenu::item { padding:6px 22px 6px 12px; border-radius:5px; }
QMenu::item:selected { background:#e6eefb; color:#1d5fd1; }
QMenu::item:disabled { color:#a5afbf; }
QMenu::separator { height:1px; background:#e6eaf1; margin:5px 4px; }
QScrollBar:vertical { background:transparent; width:13px; margin:0; }
QScrollBar::handle:vertical { background:#b3bdcc; border-radius:4px; min-height:36px; margin:2px 3px; }
QScrollBar::handle:vertical:hover { background:#8e9bb0; }
QScrollBar:horizontal { background:transparent; height:13px; }
QScrollBar::handle:horizontal { background:#b3bdcc; border-radius:4px; min-width:36px; margin:3px 2px; }
QScrollBar::add-line, QScrollBar::sub-line { width:0; height:0; }
QScrollBar::add-page, QScrollBar::sub-page { background:transparent; }
QSlider::groove:horizontal { height:4px; background:#d5dce6; border-radius:2px; }
QSlider::sub-page:horizontal { background:#1d5fd1; border-radius:2px; }
QSlider::handle:horizontal { width:14px; height:14px; margin:-5px 0; border-radius:7px; background:#1d5fd1; }
QToolTip { background:#26324a; color:#ffffff; border:0; padding:5px; }
QDialog, QMessageBox { background:#f7f9fc; }
QCheckBox::indicator { width:14px; height:14px; border:1px solid #8e9bb0; border-radius:3px; background:#ffffff; }
QCheckBox::indicator:checked { background:#1d5fd1; border-color:#1d5fd1; }
QListWidget { background:#ffffff; border:1px solid #cfd7e3; border-radius:8px; outline:0; }
QListWidget::item { padding:8px 10px; border-bottom:1px solid #e6eaf1; }
QListWidget::item:hover, QListWidget::item:selected { background:#e6eefb; color:#26324a; }
QListWidget::item:disabled { color:#a5afbf; }
QAbstractItemView { background:#ffffff; color:#26324a; selection-background-color:#dbe7fb; selection-color:#26324a; }
QScrollArea, #rolagem { background:transparent; }
#comparar { background:#ffffff; border:1px solid #dde3ec; border-radius:8px; }
#antes { background:#f7f9fc; color:#5b6880; }
#alerta { color:#d0531f; font-weight:600; }
QProgressBar { background:#d5dce6; border:0; border-radius:3px; }
QProgressBar::chunk { background:#1d5fd1; border-radius:3px; }
#andamento { background:#ffffff; border:1px solid #dde3ec; border-radius:10px; }
#estado { font-size:17px; font-weight:700; color:#1d5fd1; }
#estado[tom="bom"], #selo[tom="bom"] { color:#15803d; }
#estado[tom="achou"], #selo[tom="achou"] { color:#b45309; }
#estado[tom="ruim"], #selo[tom="ruim"] { color:#b91c1c; }
#selo { font-size:14px; font-weight:600; color:#5b6880; }
#porcento { font-size:17px; font-weight:700; color:#26324a; }
#vazio { color:#6b778d; font-size:14px; }
#barra_ia { border-radius:7px; }
#barra_ia::chunk { border-radius:7px; }
#barra_ia[tom="bom"]::chunk, #barra_ia[tom="achou"]::chunk { background:#15803d; }
#barra_ia[tom="ruim"]::chunk { background:#b91c1c; }
#recentes { background:#ffffff; }
#limpa { border:0; border-radius:0; background:transparent; }
#titulo_pagina { font-size:19px; font-weight:600; }
#nome_peca { font-size:17px; font-weight:600; }
#sobre_nome { font-size:24px; font-weight:700; }
#sobre_autor { font-size:15px; font-weight:600; margin-top:10px; }
#sobre_fraco { color:#6b778d; }
"""

CORES_LETRA = ["000000", "404040", "7F7F7F", "BFBFBF", "FFFFFF", "C00000", "FF0000", "F08A12", "FFC000", "7030A0",
               "1F3864", "1D5FD1", "00A0C8", "00703C", "70AD47"]


class BotaoCor(QToolButton):
    """Clique aplica a última cor, a setinha abre a paleta."""
    escolheu = Signal(object)

    def __init__(self, tipo, atual, cores, dica):
        super().__init__()
        self.tipo, self.atual = tipo, atual
        self.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setIconSize(QSize(20, 20))
        self.setToolTip(dica)
        self.clicked.connect(lambda: self.escolheu.emit(self.atual))
        m = QMenu(self)
        quadro = QWidget()
        g = QGridLayout(quadro)
        g.setContentsMargins(6, 6, 6, 6)
        g.setSpacing(5)
        for i, c in enumerate(cores):
            b = QToolButton()
            b.setFixedSize(26, 26)
            b.setToolTip("#" + c)
            b.setStyleSheet("QToolButton{background:#%s;border:1px solid #b8c2d0;border-radius:5px}"
                            "QToolButton:hover{border:2px solid #1d5fd1}" % c)
            b.clicked.connect(lambda _=False, c=c: (m.close(), self.usar(c)))
            g.addWidget(b, i // 5, i % 5)
        a = QWidgetAction(m)
        a.setDefaultWidget(quadro)
        m.addAction(a)
        if tipo != "realce":
            m.addAction("Mais cores...", self._mais)
        if tipo != "letra":
            m.addAction("Sem realce" if tipo == "realce" else "Sem cor", lambda: self.escolheu.emit(None))
        self.setMenu(m)
        self.setIcon(_icone_cor(tipo, "#" + atual))

    def _mais(self):
        c = QColorDialog.getColor(QColor("#" + self.atual), self.window(), "Escolher cor")
        if c.isValid():
            self.usar(c.name()[1:].upper())

    def usar(self, cor):
        self.atual = cor
        self.setIcon(_icone_cor(self.tipo, "#" + cor))
        self.escolheu.emit(cor)


class Faixa(QWidget):
    """Topo da janela: logotipo, abas e, embaixo, os botões da aba escolhida."""

    def __init__(self, logotipo):
        super().__init__()
        self.setObjectName("faixa")
        fora = QVBoxLayout(self)
        fora.setContentsMargins(0, 0, 0, 0)
        fora.setSpacing(0)
        topo = QFrame()
        topo.setObjectName("topo")
        self.topo = QHBoxLayout(topo)
        self.topo.setContentsMargins(12, 0, 12, 0)
        self.topo.setSpacing(2)
        marca = QLabel()
        marca.setPixmap(QIcon(str(logotipo)).pixmap(QSize(30, 30)))
        self.topo.addWidget(marca)
        self.topo.addSpacing(10)
        self.grupo = QButtonGroup(self)
        self.pilha = QStackedWidget()
        self.pilha.setFixedHeight(100)
        self.abas = {}
        self.fim_abas = self.topo.count()
        self.topo.addStretch(1)
        fora.addWidget(topo)
        fora.addWidget(self.pilha)

    def aba(self, nome, grupos):
        """grupos = [(legenda, layout ou widget), ...]"""
        b = QToolButton()
        b.setObjectName("aba")
        b.setText(nome)
        b.setCheckable(True)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.grupo.addButton(b)
        self.topo.insertWidget(self.fim_abas, b)
        self.fim_abas += 1
        pag = QFrame()
        pag.setObjectName("pagina")
        linha = QHBoxLayout(pag)
        linha.setContentsMargins(12, 6, 12, 4)
        linha.setSpacing(8)
        for i, (legenda, conteudo) in enumerate(grupos):
            if i:
                r = QFrame()
                r.setObjectName("risco")
                r.setFixedSize(1, 66)
                linha.addWidget(r)
            c = QVBoxLayout()
            c.setSpacing(1)
            c.addLayout(conteudo)
            c.addStretch(1)
            t = QLabel(legenda)
            t.setObjectName("grupo")
            t.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            c.addWidget(t)
            linha.addLayout(c)
        linha.addStretch(1)
        self.pilha.addWidget(pag)
        b.toggled.connect(lambda on, p=pag: on and self.pilha.setCurrentWidget(p))
        self.abas[nome] = b

    def abrir(self, nome):
        self.abas[nome].setChecked(True)

    def contexto(self, nome, ligado):
        """Aba que só existe enquanto há uma tabela ou imagem em uso."""
        aba = self.abas[nome]
        if ligado and aba.isHidden():
            aba.show()
        elif not ligado and not aba.isHidden():
            if self.atual() == nome:
                self.abrir("Início")
            aba.hide()

    def atual(self):
        return next((n for n, b in self.abas.items() if b.isChecked()), None)


def botao(acao, grande=False, texto=False, nome=None):
    b = QToolButton()
    b.setDefaultAction(acao)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    if grande:
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        b.setIconSize(QSize(26, 26))
        b.setMinimumSize(68, 66)
    else:
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon if texto and not acao.icon().isNull()
                             else Qt.ToolButtonStyle.ToolButtonTextOnly if acao.icon().isNull()
                             else Qt.ToolButtonStyle.ToolButtonIconOnly)
        b.setIconSize(QSize(20, 20))
        b.setMinimumSize(30, 29)
    if nome:
        b.setObjectName(nome)
    return b


def linhas(*filas):
    """Empilha filas de botões."""
    v = QVBoxLayout()
    v.setSpacing(3)
    for fila in filas:
        h = QHBoxLayout()
        h.setSpacing(2)
        for w in fila:
            h.addWidget(w)
        h.addStretch(1)
        v.addLayout(h)
    return v
