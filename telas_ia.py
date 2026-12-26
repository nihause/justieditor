# -*- coding: utf-8 -*-
"""Janelas da IA: Configurar IA, Configurar Formalizar e a conferência do Formalizar."""
import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget)

import ia


def _texto(t, nome=""):
    r = QLabel(t)
    r.setObjectName(nome)
    r.setWordWrap(True)
    r.setTextFormat(Qt.TextFormat.PlainText)
    return r


def _tom(w, tom):
    """Cor do texto ou da barra: "" trabalhando, bom, achou ou ruim."""
    w.setProperty("tom", tom)
    w.style().unpolish(w)
    w.style().polish(w)


def _quantos(n, um="parágrafo", varios="parágrafos"):
    return "%d %s" % (n, um if n == 1 else varios)


def _duracao(s):
    return _quantos(max(1, round(s)), "segundo", "segundos") if s < 90 else _quantos(round(s / 60), "minuto", "minutos")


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
        self.feitos, self.falhas, self.motivo, self.acabou = 0, 0, "", False
        self.inicio = self.desde = time.monotonic()
        self.tempos = []                            # [(segundos, letras)] do que já veio, para calcular o resto
        cabeca = QFrame()
        cabeca.setObjectName("andamento")
        a = QVBoxLayout(cabeca)
        a.setContentsMargins(16, 13, 16, 13)
        a.setSpacing(8)
        h = QHBoxLayout()
        self.estado, self.porcento = _texto("Começando...", "estado"), QLabel("0%")
        self.porcento.setObjectName("porcento")
        h.addWidget(self.estado, 1)
        h.addWidget(self.porcento)
        a.addLayout(h)
        self.barra = QProgressBar()
        self.barra.setObjectName("barra_ia")
        self.barra.setRange(0, 1000)
        self.barra.setTextVisible(False)
        self.barra.setFixedHeight(14)
        a.addWidget(self.barra)
        self.agora = _texto("", "sobre_fraco")
        a.addWidget(self.agora)
        h = QHBoxLayout()
        h.setSpacing(22)
        self.selos = [QLabel() for _ in range(3)]   # com mudança, já certos, sem resposta
        for s in self.selos:
            s.setObjectName("selo")
            h.addWidget(s)
        h.addStretch(1)
        a.addLayout(h)
        v.addWidget(cabeca)
        dentro = QWidget()
        dentro.setObjectName("rolagem")
        self.lista = QVBoxLayout(dentro)
        self.lista.setSpacing(10)
        self.vazio = _texto("", "vazio")
        self.vazio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.vazio.setMinimumHeight(150)
        self.lista.addWidget(self.vazio)
        self.lista.addStretch(1)
        rol = QScrollArea()
        rol.setWidgetResizable(True)
        rol.setFrameShape(QFrame.Shape.NoFrame)
        rol.setWidget(dentro)
        v.addWidget(rol, 1)
        h = QHBoxLayout()
        self.dica = _texto("Confira antes de aceitar. Você pode corrigir o texto novo aqui mesmo.", "sobre_fraco")
        h.addWidget(self.dica, 1)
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
        self.relogio = QTimer(self)
        self.relogio.timeout.connect(self._andar)
        self.relogio.start(250)
        self.vazio.setText("Os parágrafos %s vão aparecer aqui, um por um." % (
            "com erro" if so_corrigir else "reescritos"))
        self._andamento()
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

    def _andamento(self):
        """Título, trecho em andamento e contagem. A barra anda em _andar()."""
        total, n = len(self.paragrafos), min(self.feitos + 1, len(self.paragrafos))
        if not self.parar.is_set():
            self.estado.setText("%s parágrafo %d de %d" % (
                "Procurando erros no" if self.so_corrigir else "Reescrevendo o", n, total))
        achados = sum(c[1] is not None for c in self.cartoes)
        for s, texto, tom in zip(self.selos, (
                _quantos(achados, "com erro", "com erro") if self.so_corrigir else _quantos(achados, "reescrito", "reescritos"),
                _quantos(self.iguais, "sem erro", "sem erro") if self.so_corrigir else _quantos(self.iguais, "já estava bom", "já estavam bons"),
                _quantos(self.falhas, "sem resposta", "sem resposta")), ("achou" if self.so_corrigir else "bom", "bom", "ruim")):
            s.setText(texto)
            _tom(s, tom if not texto.startswith("0 ") else "")
        self.selos[2].setVisible(self.falhas > 0)
        self._andar()

    def _previsto(self, letras):
        """Segundos que um parágrafo deste tamanho deve levar, pelo que já foi visto."""
        if not self.tempos:
            return 12 + letras / 25
        return max(1.0, sum(t for t, _ in self.tempos) / max(1, sum(n for _, n in self.tempos)) * letras)

    def _andar(self):
        """A IA só responde no fim de cada parágrafo. Dentro dele a barra anda pelo tempo previsto, sem completar."""
        if self.acabou or self.feitos >= len(self.paragrafos):
            return
        total, passou = len(self.paragrafos), time.monotonic() - self.desde
        texto = self.paragrafos[self.feitos][1]
        previsto = self._previsto(len(texto))
        parte = (self.feitos + 0.9 * passou / (passou + previsto * 0.6)) / total
        self.barra.setValue(max(self.barra.value(), int(parte * 1000)))
        self.porcento.setText("%d%%" % (self.barra.value() // 10))
        trecho = " ".join(texto.split())
        linha = "“%s”   Há %d s neste parágrafo." % (trecho[:70] + ("..." if len(trecho) > 70 else ""), passou)
        if self.tempos and total - self.feitos > 1 and not self.parar.is_set():
            falta = max(0, previsto - passou) + sum(self._previsto(len(t)) for _, t in self.paragrafos[self.feitos + 1:])
            linha += " Faltam cerca de %s." % (_quantos(round(falta / 60), "minuto", "minutos") if falta >= 90 else
                                               _quantos(max(5, round(falta / 5) * 5), "segundo", "segundos"))
        elif not self.tempos:
            linha += " O primeiro demora mais."
        self.agora.setText(linha)

    def _parar(self):
        self.parar.set()
        self.interromper.setEnabled(False)
        self.estado.setText("Parando depois deste parágrafo...")

    def _fim(self):
        """Diz com todas as letras o que aconteceu. Parágrafo que não foi lido nunca conta como certo."""
        self.acabou = True
        self.relogio.stop()
        self.interromper.hide()
        total, achados = len(self.paragrafos), sum(c[1] is not None for c in self.cartoes)
        lidos = achados + self.iguais
        faltou = total - lidos
        self._andamento()
        if faltou == 0:
            self.barra.setValue(1000)
        else:
            self.barra.setValue(max(20, lidos * 1000 // total))
        self.porcento.setText("%d%%" % (lidos * 100 // total))
        if achados:
            tom = "achou" if self.so_corrigir else "bom"
            texto = ("Pronto. Achei erro em %s." if self.so_corrigir else "Pronto. %s para conferir.") % _quantos(achados)
        elif faltou == 0:
            tom, texto = "bom", "Pronto. Nenhum erro encontrado." if self.so_corrigir else "Pronto. O texto já estava bom."
        else:
            tom, texto = "", "Parado."
        if faltou and self.motivo:                  # erro da IA vale mais que o resto
            tom, texto = "ruim", "A IA parou com erro." if not achados else "Achei mudança em %s, mas a IA falhou no resto." % _quantos(achados)
        elif faltou and achados:
            texto = "Parado. Achei mudança em %s." % _quantos(achados)
        for w in (self.estado, self.barra):
            _tom(w, tom)
        self.estado.setText(texto)
        linha = "Conferi %d de %s em %s." % (lidos, _quantos(total), _duracao(time.monotonic() - self.inicio))
        if faltou:
            linha += " %s." % _quantos(faltou, "não foi conferido", "não foram conferidos")
        if achados:
            linha += " Confira abaixo e clique em Aplicar marcados."
        self.agora.setText(linha)
        if not self.cartoes:
            self.vazio.setText("A IA leu tudo e não mudou nada." if faltou == 0 else "Nada mudou na sua peça.")
        if not achados:
            self.dica.setText("")
            self.aceitar.hide()
            self.sair.setText("Fechar")

    def _chegou(self, x):
        tipo, i, texto = x
        if tipo == "fim":
            self._fim()
            return
        agora = time.monotonic()
        if tipo == "novo":
            self.tempos.append((agora - self.desde, max(1, len(self.paragrafos[i][1]))))
        self.desde, self.feitos = agora, i + 1
        chave, antes = self.paragrafos[i]
        if tipo == "novo" and texto == antes.strip():
            self.iguais += 1
            self._andamento()
            return
        self.vazio.hide()
        q = QFrame()
        q.setObjectName("comparar")
        g = QVBoxLayout(q)
        if tipo == "erro":
            g.addWidget(_texto(texto, "alerta"))
            g.addWidget(_texto(antes[:200], "sobre_fraco"))
            self.cartoes.append((chave, None, None))
            self.falhas, self.motivo = self.falhas + 1, texto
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
            for w in (velho, novo):
                w.setMaximumHeight(novo.minimumHeight())
            for nome, w in (("Antes", velho), ("Depois", novo)):
                c = QVBoxLayout()
                c.addWidget(_texto(nome, "grupo"))
                c.addWidget(w)
                h.addLayout(c, 1)
            g.addLayout(h)
            self.cartoes.append((chave, marca, novo))
        self.lista.insertWidget(self.lista.count() - 1, q)
        self._andamento()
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
