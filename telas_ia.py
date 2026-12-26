# -*- coding: utf-8 -*-
"""Janelas da IA: Configurar IA, Configurar Formalizar e a conferência do Formalizar."""
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget)

import ia


def _texto(t, nome=""):
    r = QLabel(t)
    r.setObjectName(nome)
    r.setWordWrap(True)
    r.setTextFormat(Qt.TextFormat.PlainText)
    return r


class _Fio(QObject):
    """Roda fora da tela e avisa por sinal, para a janela não travar."""
    veio = Signal(object)

    def rodar(self, funcao):
        threading.Thread(target=funcao, args=(self._mandar,), daemon=True).start()

    def _mandar(self, x):
        try:
            self.veio.emit(x)
        except RuntimeError:
            pass                                    # a janela já foi fechada


class ConfigurarIA(QDialog):
    def __init__(self, pai):
        super().__init__(pai)
        self.setWindowTitle("Configurar IA")
        self.setMinimumWidth(540)
        cfg = ia.ler()
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(12)
        v.addWidget(_texto("O texto que você mandar formalizar vai para este endereço.", "sobre_fraco"))
        f = QFormLayout()
        f.setSpacing(10)
        self.url, self.chave, self.modelo = QLineEdit(cfg["url"]), QLineEdit(cfg["chave"]), QComboBox()
        self.url.setPlaceholderText(ia.URL)
        self.chave.setEchoMode(QLineEdit.EchoMode.Password)
        self.chave.setPlaceholderText("Cole aqui a chave da API")
        self.modelo.addItem("Padrão do servidor", "")
        if cfg["modelo"]:
            self.modelo.addItem(cfg["modelo"], cfg["modelo"])
            self.modelo.setCurrentIndex(1)
        ver = QPushButton("Mostrar")
        ver.setCheckable(True)
        ver.setAutoDefault(False)
        ver.toggled.connect(lambda on: (ver.setText("Esconder" if on else "Mostrar"), self.chave.setEchoMode(
            QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password)))
        h = QHBoxLayout()
        h.addWidget(self.chave, 1)
        h.addWidget(ver)
        f.addRow("Endereço (URL)", self.url)
        f.addRow("Chave da API", h)
        f.addRow("Modelo", self.modelo)
        v.addLayout(f)
        self.aviso = _texto("Clique em Testar conexão para conferir e listar os modelos.", "sobre_fraco")
        self.aviso.setMinimumHeight(38)
        v.addWidget(self.aviso)
        h = QHBoxLayout()
        self.testar_, salvar, sair = QPushButton("Testar conexão"), QPushButton("Salvar"), QPushButton("Cancelar")
        self.testar_.setAutoDefault(False)
        sair.setAutoDefault(False)
        salvar.setDefault(True)
        self.testar_.clicked.connect(self.testar)
        salvar.clicked.connect(self.salvar)
        sair.clicked.connect(self.reject)
        h.addWidget(self.testar_)
        h.addStretch(1)
        h.addWidget(sair)
        h.addWidget(salvar)
        v.addLayout(h)
        self.fio = _Fio(self)
        self.fio.veio.connect(self._resposta)

    def _dados(self):
        return {"url": self.url.text(), "chave": self.chave.text().strip(), "modelo": self.modelo.currentData() or ""}

    def testar(self):
        cfg = self._dados()
        self.testar_.setEnabled(False)
        self.aviso.setText("Testando...")

        def f(mandar):
            try:
                mandar(ia.modelos(cfg))
            except ia.Erro as e:
                mandar(str(e))
        self.fio.rodar(f)

    def _resposta(self, x):
        self.testar_.setEnabled(True)
        if isinstance(x, str):
            self.aviso.setText(x)
            return
        atual = self.modelo.currentData()
        self.modelo.clear()
        self.modelo.addItem("Padrão do servidor", "")
        for m in x:
            self.modelo.addItem(m, m)
        self.modelo.setCurrentIndex(max(0, self.modelo.findData(atual)))
        self.aviso.setText("Conectou. Modelos disponíveis: %s." % ", ".join(x) if x else
                           "O endereço e a chave estão certos, mas nenhum modelo respondeu. Veja se o Ollama está aberto.")

    def salvar(self):
        try:
            ia.gravar(**self._dados())
        except (ia.Erro, OSError) as e:
            self.aviso.setText(str(e))
            return
        self.accept()


class ConfigurarFormalizar(QDialog):
    def __init__(self, pai):
        super().__init__(pai)
        self.setWindowTitle("Configurar Formalizar")
        self.resize(640, 440)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(10)
        v.addWidget(_texto("Diga como a IA deve reescrever. Uma regra por linha funciona melhor.", "sobre_fraco"))
        self.regras = QPlainTextEdit(ia.ler()["instrucao"])
        v.addWidget(self.regras, 1)
        self.aviso = _texto("", "sobre_fraco")
        v.addWidget(self.aviso)
        h = QHBoxLayout()
        voltar, salvar, sair = QPushButton("Voltar ao padrão"), QPushButton("Salvar"), QPushButton("Cancelar")
        voltar.clicked.connect(lambda: self.regras.setPlainText(ia.INSTRUCAO))
        salvar.clicked.connect(self.salvar)
        sair.clicked.connect(self.reject)
        h.addWidget(voltar)
        h.addStretch(1)
        h.addWidget(sair)
        h.addWidget(salvar)
        v.addLayout(h)

    def salvar(self):
        t = self.regras.toPlainText().strip()
        if len(t) > ia.MAIOR_INSTRUCAO:
            self.aviso.setText("Texto grande demais: %d letras. O limite é %d." % (len(t), ia.MAIOR_INSTRUCAO))
            return
        try:
            ia.gravar(instrucao=t)
        except (ia.Erro, OSError) as e:
            self.aviso.setText(str(e))
            return
        self.accept()


class Formalizar(QDialog):
    """Mostra antes e depois de cada parágrafo. Nada entra na peça sem o advogado aceitar."""

    def __init__(self, pai, paragrafos, so_corrigir=False):
        """paragrafos = [(chave, texto), ...]"""
        super().__init__(pai)
        self.so_corrigir = so_corrigir
        self.setWindowTitle("Corrigir com IA" if so_corrigir else "Formalizar com IA")
        self.resize(900, 640)
        self.paragrafos, self.cartoes, self.iguais = paragrafos, [], 0
        self.parar = threading.Event()
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 14)
        self.estado = _texto("Preparando...")
        self.barra = QProgressBar()
        self.barra.setRange(0, len(paragrafos))
        self.barra.setTextVisible(False)
        self.barra.setFixedHeight(6)
        v.addWidget(self.estado)
        v.addWidget(self.barra)
        dentro = QWidget()
        dentro.setObjectName("rolagem")
        self.lista = QVBoxLayout(dentro)
        self.lista.setSpacing(10)
        self.lista.addStretch(1)
        rol = QScrollArea()
        rol.setWidgetResizable(True)
        rol.setFrameShape(QFrame.Shape.NoFrame)
        rol.setWidget(dentro)
        v.addWidget(rol, 1)
        h = QHBoxLayout()
        h.addWidget(_texto("Confira antes de aceitar. Você pode corrigir o texto novo aqui mesmo.", "sobre_fraco"), 1)
        self.interromper, self.sair = QPushButton("Parar"), QPushButton("Cancelar")
        self.aceitar = QPushButton("Aplicar marcados")
        for b in (self.interromper, self.sair, self.aceitar):
            b.setAutoDefault(False)
            h.addWidget(b)
        self.interromper.clicked.connect(self._parar)
        self.sair.clicked.connect(self.reject)
        self.aceitar.clicked.connect(self.accept)
        self.aceitar.setEnabled(False)
        v.addLayout(h)
        self.fio = _Fio(self)
        self.fio.veio.connect(self._chegou)
        self.finished.connect(lambda *_: self.parar.set())
        self._andamento(0)
        cfg = ia.ler()

        def f(mandar):
            for i, (chave, texto) in enumerate(paragrafos):
                if self.parar.is_set():
                    break
                try:
                    mandar(("novo", i, ia.formalizar(texto, cfg, so_corrigir)))
                except ia.Erro as e:
                    mandar(("erro", i, str(e)))
                    if len(texto) <= ia.MAIOR_PARAGRAFO and "cortada" not in str(e):
                        break                       # chave, rede ou servidor: os próximos falhariam igual
            mandar(("fim", 0, ""))
        self.fio.rodar(f)

    def _andamento(self, i):
        self.barra.setValue(i)
        self.estado.setText("%s parágrafo %d de %d. O primeiro demora mais." % (
            "Corrigindo" if self.so_corrigir else "Formalizando", min(i + 1, len(self.paragrafos)), len(self.paragrafos)))

    def _parar(self):
        self.parar.set()
        self.interromper.setEnabled(False)
        self.estado.setText("Parando depois deste parágrafo...")

    def _chegou(self, x):
        tipo, i, texto = x
        if tipo == "fim":
            self.interromper.hide()
            self.barra.hide()
            erros = [c for c in self.cartoes if c[1] is None]
            n = len(self.cartoes) - len(erros)
            t = "Pronto. %s para conferir." % ("1 parágrafo" if n == 1 else "%d parágrafos" % n)
            if self.iguais:
                t += " %d já estavam bons." % self.iguais if self.iguais > 1 else " 1 já estava bom."
            self.estado.setText(t if n or not erros else "Não deu certo.")
            return
        if not self.parar.is_set():
            self._andamento(i + 1)
        chave, antes = self.paragrafos[i]
        if tipo == "novo" and texto == antes.strip():
            self.iguais += 1
            return
        q = QFrame()
        q.setObjectName("comparar")
        g = QVBoxLayout(q)
        if tipo == "erro":
            g.addWidget(_texto(texto, "alerta"))
            g.addWidget(_texto(antes[:200], "sobre_fraco"))
            self.cartoes.append((chave, None, None))
        else:
            avisos = ia.alertas(antes, texto)
            if self.so_corrigir:
                outras = ia.trocou_palavras(antes, texto)
                if outras:
                    avisos.append("trocou palavras: " + ", ".join(outras[:6]))
            marca = QCheckBox("Usar o texto novo")
            marca.setChecked(not avisos)
            marca.toggled.connect(self._contar)
            g.addWidget(marca)
            if avisos:
                g.addWidget(_texto("Atenção: " + ", ".join(avisos) + ".", "alerta"))
            if self.so_corrigir:
                g.addWidget(_texto("Mudou: " + ",  ".join(
                    "%s → %s" % (a or "(nada)", b or "(tirou)") for a, b in ia.mudancas(antes, texto)[:30])))
            nomes = ia.nomes(antes, texto)
            if nomes:
                g.addWidget(_texto("Confira se o nome se escreve assim: " + ", ".join(nomes), "alerta"))
            h = QHBoxLayout()
            novo = QPlainTextEdit(texto.replace("\u2028", "\n"))
            novo.setMinimumHeight(max(90, min(260, 26 + 19 * (len(texto) // 52 + 1))))
            velho = QPlainTextEdit(antes.replace("\u2028", "\n"))
            velho.setReadOnly(True)
            velho.setObjectName("antes")
            for nome, w in (("Antes", velho), ("Depois", novo)):
                c = QVBoxLayout()
                c.addWidget(_texto(nome, "grupo"))
                c.addWidget(w)
                h.addLayout(c, 1)
            g.addLayout(h)
            self.cartoes.append((chave, marca, novo))
        self.lista.insertWidget(self.lista.count() - 1, q)
        self._contar()

    def _contar(self, *_):
        self.aceitar.setEnabled(any(m is not None and m.isChecked() for _, m, _ in self.cartoes))

    def escolhidos(self):
        """[(chave, texto novo)] do que foi aceito."""
        saida = []
        for chave, marca, novo in self.cartoes:
            if marca is not None and marca.isChecked():
                antes = dict(self.paragrafos)[chave]
                t = "\u2028".join(x.strip() for x in novo.toPlainText().splitlines() if x.strip())
                if "\u2028" not in antes:
                    t = t.replace("\u2028", " ")
                if t:
                    saida.append((chave, t))
        return saida
