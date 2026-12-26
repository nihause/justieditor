# -*- coding: utf-8 -*-
"""Tela Recentes: peças abertas, pastas usadas e as informações da peça escolhida."""
import os
import re
import subprocess
import sys
import threading
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from lxml import etree
from PySide6.QtCore import QEvent, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMenu, QPushButton, QScrollArea, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

import faixa
import preferencias

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
CNJ = re.compile(r"\b\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}\b")
CAMINHO, DADOS, SUMIU = Qt.ItemDataRole.UserRole, Qt.ItemDataRole.UserRole + 1, Qt.ItemDataRole.UserRole + 2


def quando(t):
    d = datetime.fromtimestamp(t)
    dias = (datetime.now().date() - d.date()).days
    return ("Hoje, " if dias == 0 else "Ontem, " if dias == 1 else d.strftime("%d/%m/%Y, ")) + d.strftime("%H:%M")


def grupo(x):
    if x.get("fixado"):
        return "Fixadas"
    dias = (datetime.now().date() - datetime.fromtimestamp(x.get("quando", 0)).date()).days
    return "Hoje" if dias <= 0 else "Ontem" if dias == 1 else "Últimos 7 dias" if dias < 7 else "Mais antigas"


def informacoes(caminho):
    """Lê o que interessa da peça sem abrir no editor. Pode demorar em pasta de rede: rodar fora da tela."""
    try:
        s = os.stat(caminho)
    except OSError:
        return {"erro": "Não achei este arquivo. Ele pode ter mudado de lugar ou de nome."}
    d = {"tamanho": s.st_size, "alterado": s.st_mtime, "criado": None, "autor": "", "texto": "",
         "palavras": 0, "processo": "", "imagens": 0, "tabelas": 0}
    try:
        with zipfile.ZipFile(caminho) as z:
            seguro = etree.XMLParser(resolve_entities=False, no_network=True)
            if "docProps/core.xml" in z.namelist():
                for e in etree.fromstring(z.read("docProps/core.xml"), seguro):
                    if not isinstance(e.tag, str):
                        continue
                    n, v = etree.QName(e).localname, (e.text or "").strip()
                    if n == "creator":
                        d["autor"] = v
                    elif n == "created" and v:
                        try:
                            t = datetime.fromisoformat(v.replace("Z", "+00:00"))
                            d["criado"] = (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()
                        except (ValueError, OverflowError, OSError):
                            pass
            corpo = etree.fromstring(z.read("word/document.xml"), seguro)
    except (OSError, KeyError, zipfile.BadZipFile, etree.XMLSyntaxError, RuntimeError):
        return {**d, "erro": "Não consegui ler esta peça. O arquivo pode estar danificado ou protegido por senha."}
    linhas = []
    for p in corpo.iter(W + "p"):
        t = "".join((e.text or "") if e.tag == W + "t" else " " for e in p.iter(W + "t", W + "tab", W + "br")).strip()
        if t:
            linhas.append(t)
    tudo = "\n".join(linhas)
    achado = CNJ.search(tudo)
    d.update(palavras=len(tudo.split()), processo=achado.group() if achado else "", texto="\n\n".join(linhas)[:1500],
             tabelas=sum(1 for _ in corpo.iter(W + "tbl")),
             imagens=sum(1 for e in corpo.iter() if isinstance(e.tag, str) and e.tag.endswith("}blip")))
    return d


def tamanho(n):
    return "%d KB" % max(1, round(n / 1024)) if n < 1024 * 1024 else ("%.1f MB" % (n / 1048576)).replace(".", ",")


class _Linha(QStyledItemDelegate):
    """Ícone, nome, pasta, data e o alfinete, como na lista do Word."""
    ALTURA = 54

    def __init__(self, lista, icone, pasta=False):
        super().__init__(lista)
        self.icone, self.pasta = icone, pasta

    def sizeHint(self, _, i):
        return QSize(100, self.ALTURA if i.data(CAMINHO) else 34)

    def alfinete(self, r):
        return QRect(r.right() - 38, r.top() + (r.height() - 26) // 2, 26, 26)

    def paint(self, p, op, i):
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r, tom = op.rect, lambda c: QColor(faixa.tom(c))
        fonte = QFont(op.font)
        if not i.data(CAMINHO):                     # título de grupo ou aviso
            fonte.setBold(bool(i.data(DADOS)))
            p.setFont(fonte)
            p.setPen(tom("#1d5fd1" if i.data(DADOS) else "#6b778d"))
            p.drawText(r.adjusted(12, 6, -8, 0), Qt.AlignmentFlag.AlignVCenter, i.data())
            p.restore()
            return
        sobre = bool(op.state & QStyle.StateFlag.State_MouseOver)
        if op.state & QStyle.StateFlag.State_Selected or sobre:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tom("#dbe7fb" if op.state & QStyle.StateFlag.State_Selected else "#e6eefb"))
            p.drawRoundedRect(r.adjusted(2, 1, -2, -1), 7, 7)
        x, sumiu = i.data(DADOS) or {}, i.data(SUMIU)
        icone = faixa.icone("abrir") if self.pasta else self.icone
        icone.paint(p, QRect(r.left() + 12, r.top() + 11, 32, 32), mode=QIcon.Mode.Disabled if sumiu else QIcon.Mode.Normal)
        fim = r.right() - 14
        if not self.pasta:
            if sobre or x.get("fixado"):
                nome = "fixado" if x.get("fixado") else "fixar"
                faixa.icone(nome).paint(p, self.alfinete(r).adjusted(4, 4, -4, -4))
            fim = r.right() - 46
            p.setFont(fonte)
            p.setPen(tom("#6b778d"))
            data = quando(x.get("quando", 0))
            larg = QFontMetrics(fonte).horizontalAdvance(data)
            p.drawText(QRect(fim - larg, r.top() + 7, larg, 20), Qt.AlignmentFlag.AlignVCenter, data)
            curto = fim - larg - 14
        else:
            curto = fim
        esq = r.left() + 56
        fm = QFontMetrics(fonte)
        p.setFont(fonte)
        p.setPen(tom("#6b778d"))
        abaixo = "Arquivo não encontrado" if sumiu else x["pasta"]
        p.drawText(QRect(esq, r.top() + 27, fim - esq, 20), Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(abaixo, Qt.TextElideMode.ElideMiddle, fim - esq))
        fonte.setPointSizeF(fonte.pointSizeF() + 1)
        fonte.setWeight(QFont.Weight.DemiBold)
        p.setFont(fonte)
        p.setPen(tom("#a5afbf" if sumiu else "#26324a"))
        p.drawText(QRect(esq, r.top() + 7, curto - esq, 20), Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(fonte).elidedText(i.data(), Qt.TextElideMode.ElideMiddle, curto - esq))
        p.restore()


class _Lista(QListWidget):
    fixou = Signal(str)

    def __init__(self, icone, pasta=False):
        super().__init__()
        self.setObjectName("limpa")
        self.setMouseTracking(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.linha = _Linha(self, icone, pasta)
        self.setItemDelegate(self.linha)

    def _no_alfinete(self, e):
        i = self.itemAt(e.position().toPoint())
        if i and i.data(CAMINHO) and not self.linha.pasta and self.linha.alfinete(
                self.visualItemRect(i)).contains(e.position().toPoint()):
            return i.data(CAMINHO)

    def mousePressEvent(self, e):
        c = self._no_alfinete(e) if e.button() == Qt.MouseButton.LeftButton else None
        if c:
            self.fixou.emit(c)
        else:
            super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        if not self._no_alfinete(e):
            super().mouseDoubleClickEvent(e)


def _rotulo(texto="", nome="", copiar=False):
    r = QLabel(texto)
    r.setObjectName(nome)
    r.setWordWrap(True)
    r.setTextFormat(Qt.TextFormat.PlainText)
    if copiar:
        r.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return r


class Pagina(QWidget):
    abrir = Signal(str)             # abrir a peça
    pasta = Signal(str)             # escolher um arquivo nessa pasta
    sair = Signal()
    _veio = Signal(str, object)
    _sumidos = Signal(object)

    def __init__(self, icone):
        super().__init__()
        self.setObjectName("recentes")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.atual = None
        icone = QIcon(str(icone))
        fora = QHBoxLayout(self)
        fora.setContentsMargins(28, 20, 28, 20)
        fora.setSpacing(24)

        c = QVBoxLayout()
        topo = QHBoxLayout()
        topo.addWidget(_rotulo("Peças recentes", "titulo_pagina"), 1)
        self.filtro = QLineEdit()
        self.filtro.setPlaceholderText("Procurar pelo nome ou pela pasta")
        self.filtro.setClearButtonEnabled(True)
        self.filtro.setFixedWidth(280)
        self.filtro.textChanged.connect(self.encher)
        self.filtro.installEventFilter(self)
        topo.addWidget(self.filtro)
        c.addLayout(topo)
        self.pecas = _Lista(icone)
        self.pecas.currentItemChanged.connect(lambda i, _: self._mostrar(i))
        self.pecas.itemActivated.connect(self._abrir)
        self.pecas.fixou.connect(self._fixar)
        self.pecas.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.pecas.customContextMenuRequested.connect(self._menu)
        c.addWidget(self.pecas, 1)
        pe = QHBoxLayout()
        pe.addWidget(_rotulo("Um clique mostra as informações. Dois cliques abrem a peça.", "sobre_fraco"), 1)
        limpar = QPushButton("Limpar lista")
        limpar.setToolTip("Só esvazia esta lista. As peças continuam onde estão, e as fixadas ficam.")
        limpar.clicked.connect(lambda: (preferencias.esquecer(), self.encher()))
        pe.addWidget(limpar)
        c.addLayout(pe)
        fora.addLayout(c, 6)

        self.lado = QWidget()
        c = QVBoxLayout(self.lado)
        c.setContentsMargins(0, 0, 0, 0)
        t = _rotulo("Pastas recentes", "titulo_pagina")
        t.setMinimumHeight(self.filtro.sizeHint().height())
        c.addWidget(t)
        self.pastas = _Lista(icone, True)
        self.pastas.itemClicked.connect(lambda i: i.data(CAMINHO) and self.pasta.emit(i.data(CAMINHO)))
        c.addWidget(self.pastas, 1)
        fora.addWidget(self.lado, 4)

        self.ficha = QFrame()
        self.ficha.setObjectName("comparar")
        v = QVBoxLayout(self.ficha)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(8)
        self.nome = _rotulo("", "nome_peca", True)
        self.onde = _rotulo("", "sobre_fraco", True)
        v.addWidget(self.nome)
        v.addWidget(self.onde)
        h = QHBoxLayout()
        self.b_abrir, self.b_pasta = QPushButton("Abrir peça"), QPushButton("Mostrar na pasta")
        self.b_abrir.setObjectName("principal")
        self.b_abrir.clicked.connect(lambda: self.atual and self.abrir.emit(self.atual))
        self.b_pasta.clicked.connect(lambda: self.atual and mostrar_na_pasta(self.atual))
        h.addWidget(self.b_abrir)
        h.addWidget(self.b_pasta)
        h.addStretch(1)
        v.addLayout(h)
        self.grade = QGridLayout()
        self.grade.setHorizontalSpacing(14)
        self.grade.setVerticalSpacing(5)
        self.grade.setColumnStretch(1, 1)
        v.addSpacing(6)
        v.addLayout(self.grade)
        self.t_comeco = _rotulo("Começo da peça", "sobre_fraco")
        v.addSpacing(6)
        v.addWidget(self.t_comeco)
        self.comeco = _rotulo("", "rolagem")
        self.comeco.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.comeco.setContentsMargins(0, 0, 8, 0)
        rol = QScrollArea()
        rol.setFrameShape(QFrame.Shape.NoFrame)
        rol.setWidgetResizable(True)
        rol.setWidget(self.comeco)
        rol.viewport().setAutoFillBackground(False)
        v.addWidget(rol, 1)
        fora.addWidget(self.ficha, 5)
        self._veio.connect(self._chegou)
        self._sumidos.connect(self._marcar_sumidos)

    # ---- listas
    def encher(self, *_):
        antes, busca = self.atual, self.filtro.text().lower().split()
        todas = preferencias.recentes()
        self.pecas.blockSignals(True)
        self.pecas.clear()
        self.pastas.clear()
        ultimo, escolhida, vistas = None, None, set()
        for x in sorted(todas, key=lambda x: not x.get("fixado")):
            c = Path(x["arquivo"])
            if not all(b in str(c).lower() for b in busca):
                continue
            g = grupo(x)
            if g != ultimo:
                self._aviso(self.pecas, g, True)
                ultimo = g
            i = QListWidgetItem(c.name)
            i.setData(CAMINHO, str(c))
            i.setData(DADOS, {**x, "pasta": str(c.parent)})
            i.setToolTip(str(c))
            self.pecas.addItem(i)
            if escolhida is None or str(c) == antes:
                escolhida = i
        for x in todas:
            c = Path(x["arquivo"]).parent
            chave = os.path.normcase(str(c))
            if chave in vistas or not all(b in str(c).lower() for b in busca):
                continue
            vistas.add(chave)
            i = QListWidgetItem(c.name or str(c))
            i.setData(CAMINHO, str(c))
            i.setData(DADOS, {"pasta": str(c)})
            i.setToolTip("Abrir uma peça de %s" % c)
            self.pastas.addItem(i)
        if escolhida is None:
            self._aviso(self.pecas, "Nada encontrado" if busca else "As peças que você abrir ou salvar aparecem aqui.")
        self.pecas.blockSignals(False)
        if escolhida is not None:
            self.pecas.setCurrentItem(escolhida)
            if str(escolhida.data(CAMINHO)) != antes:
                self.pecas.scrollToTop()
        self._mostrar(escolhida)
        caminhos = [x["arquivo"] for x in todas]
        threading.Thread(target=lambda: self._mandar(
            self._sumidos, {c for c in caminhos if not os.path.exists(c)}), daemon=True).start()

    @staticmethod
    def _aviso(lista, texto, titulo=False):
        i = QListWidgetItem(texto)
        i.setData(DADOS, titulo)
        i.setFlags(Qt.ItemFlag.NoItemFlags)
        lista.addItem(i)

    @staticmethod
    def _mandar(sinal, *x):
        try:
            sinal.emit(*x)
        except RuntimeError:
            pass                                    # o programa já fechou

    def _marcar_sumidos(self, quais):
        for n in range(self.pecas.count()):
            i = self.pecas.item(n)
            if i.data(CAMINHO):
                i.setData(SUMIU, i.data(CAMINHO) in quais)

    def _abrir(self, i):
        if i.data(CAMINHO):
            self.abrir.emit(i.data(CAMINHO))

    def _fixar(self, caminho):
        preferencias.fixar(caminho)
        self.encher()

    def _menu(self, ponto):
        i = self.pecas.itemAt(ponto)
        c = i.data(CAMINHO) if i else None
        if not c:
            return
        m = QMenu(self)
        m.addAction("Abrir peça", lambda: self.abrir.emit(c))
        m.addAction("Mostrar na pasta", lambda: mostrar_na_pasta(c))
        m.addAction("Desafixar" if i.data(DADOS).get("fixado") else "Fixar no topo", lambda: self._fixar(c))
        m.addSeparator()
        m.addAction("Tirar da lista", lambda: (preferencias.esquecer(c), self.encher()))
        m.exec(self.pecas.viewport().mapToGlobal(ponto))

    # ---- ficha da peça
    def _mostrar(self, i):
        c = i.data(CAMINHO) if i is not None else None
        self.atual = c
        self.ficha.setVisible(bool(c))
        if not c:
            return
        self.nome.setText(Path(c).stem)
        self.onde.setText(str(Path(c).parent))
        self._preencher([("Aberta aqui", quando(i.data(DADOS).get("quando", 0)))], "Lendo a peça...")
        threading.Thread(target=lambda: self._mandar(self._veio, c, informacoes(c)), daemon=True).start()

    def _chegou(self, caminho, d):
        if caminho != self.atual:
            return
        x = next((x for x in preferencias.recentes() if x["arquivo"] == caminho), {})
        self.b_abrir.setEnabled("erro" not in d or "tamanho" in d)
        linhas = [("Processo", d.get("processo")), ("Aberta aqui", quando(x.get("quando", 0)))]
        if "tamanho" in d:
            linhas += [("Alterada", quando(d["alterado"])),
                       ("Criada", quando(d["criado"]) if d["criado"] else ""), ("Autor", d["autor"])]
            if x.get("paginas") and abs(x.get("alterado", 0) - d["alterado"]) < 2:      # não mudou desde então
                linhas.append(("Páginas", str(x["paginas"])))
            linhas += [("Palavras", "{:,}".format(d["palavras"]).replace(",", ".") if d["palavras"] else ""),
                       ("Contém", ", ".join("%d %s" % (n, um if n == 1 else varios) for n, um, varios in (
                           (d["tabelas"], "tabela", "tabelas"), (d["imagens"], "imagem", "imagens")) if n)),
                       ("Tamanho", tamanho(d["tamanho"]))]
        self._preencher(linhas, d.get("erro") or d["texto"] or "Esta peça está sem texto.")

    def _preencher(self, linhas, texto):
        while self.grade.count():
            w = self.grade.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        for n, (nome, valor) in enumerate((a, b) for a, b in linhas if b):
            r = _rotulo(nome, "sobre_fraco")
            r.setWordWrap(False)
            self.grade.addWidget(r, n, 0, Qt.AlignmentFlag.AlignTop)
            self.grade.addWidget(_rotulo(valor, copiar=True), n, 1)
        self.comeco.setText(texto)

    # ---- teclado e tamanho
    def eventFilter(self, w, e):
        if e.type() == QEvent.Type.KeyPress and e.key() in (Qt.Key.Key_Down, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if e.key() == Qt.Key.Key_Down:
                self.pecas.setFocus()
            elif self.atual:
                self.abrir.emit(self.atual)
            return True
        return super().eventFilter(w, e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.sair.emit()
        else:
            super().keyPressEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.lado.setVisible(self.width() >= 1250)  # em janela estreita as pastas dão lugar ao resto


def mostrar_na_pasta(caminho):
    if os.name == "nt":
        if os.path.exists(caminho):
            subprocess.Popen('explorer /select,"%s"' % os.path.normpath(caminho))
        elif os.path.isdir(os.path.dirname(caminho)):
            os.startfile(os.path.dirname(caminho))
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", os.path.dirname(caminho)])
