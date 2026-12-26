# -*- coding: utf-8 -*-
"""Telas da atualização e da escolha do papel timbrado."""
import time

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QProgressDialog

import atualizador
import autosalvar
import papel
import preferencias
import versao
from telas_ia import _Fio

INTERVALO = 6 * 3600


class Atualizar(QObject):
    """Procura sozinho ao abrir e a cada 6 horas. Só instala com o sim do usuário."""

    def __init__(self, janela):
        super().__init__(janela)
        self.janela, self.ocupado, self.quieto, self.barra = janela, False, True, None
        self.fio = _Fio(self)
        self.fio.veio.connect(self._veio)
        self.relogio = QTimer(self)
        self.relogio.timeout.connect(self.sozinho)

    def ligar(self):
        if atualizador.CONGELADO:                   # rodando pelas fontes quem atualiza é o git
            self.relogio.start(INTERVALO * 1000)
            QTimer.singleShot(4000, self.sozinho)

    def sozinho(self):
        c = preferencias.ler()
        if c.get("atualizar", True) and time.time() - float(c.get("procurou", 0)) >= INTERVALO:
            self.procurar(True)

    def procurar(self, quieto=False):
        if self.ocupado:
            return
        if not atualizador.CONGELADO:
            self._dizer("Esta cópia roda direto das fontes e não se atualiza sozinha. Instale o JustiEditor por %s "
                        "para receber as atualizações." % atualizador.PAGINA)
            return
        self.ocupado, self.quieto = True, quieto

        def f(mandar):
            try:
                mandar(("achou", atualizador.buscar()))
            except atualizador.ErroAtualizacao as e:
                mandar(("erro", str(e)))
            except Exception as e:                  # nunca deixar a busca presa em "ocupado"
                mandar(("erro", "Não consegui procurar atualizações: %s" % e))
        self.fio.rodar(f)

    def _dizer(self, texto):
        QMessageBox.information(self.janela, "JustiEditor", texto)

    def _veio(self, x):
        tipo, valor = x
        if tipo == "achou":
            if valor is not None and self.quieto and QApplication.activeModalWidget():
                self.ocupado = False                # não interrompe outra janela: fica para a próxima
                return
            preferencias.mudar(procurou=time.time())
            if valor is not None:
                self._perguntar(valor)
                return
            self.ocupado = False
            if not self.quieto:
                self._dizer("Você já está na versão mais nova, a %s." % versao.NOME_VERSAO)
        elif tipo == "baixou":
            self._fechar_barra()
            self._instalar(valor)
        else:
            self.ocupado = False
            self._fechar_barra()
            if valor and not self.quieto:
                QMessageBox.warning(self.janela, "JustiEditor", valor)

    def _fechar_barra(self):
        if self.barra is not None:
            self.barra.blockSignals(True)
            self.barra.close()
            self.barra.deleteLater()
            self.barra = None

    def _perguntar(self, nova):
        cx = QMessageBox(QMessageBox.Icon.Information, "JustiEditor",
                         "Há uma versão nova, a %s. A sua é a %s." % (nova["versao"], versao.NOME_VERSAO), parent=self.janela)
        cx.setTextFormat(Qt.TextFormat.PlainText)
        cx.setInformativeText((nova["notas"][:900] + "\n\n" if nova["notas"] else "") +
                              "O programa fecha, atualiza e abre de novo. Suas peças e configurações ficam como estão.")
        sim = cx.addButton("Atualizar agora", QMessageBox.ButtonRole.AcceptRole)
        cx.addButton("Depois", QMessageBox.ButtonRole.RejectRole)
        cx.exec()
        if cx.clickedButton() is not sim:
            self.ocupado = False
            return
        self.quieto = False
        self.barra = barra = QProgressDialog("Baixando a versão %s..." % nova["versao"], "Cancelar", 0, 100, self.janela)
        barra.setWindowTitle("JustiEditor")
        barra.setWindowModality(Qt.WindowModality.WindowModal)
        barra.setMinimumDuration(0)
        barra.setAutoClose(False)
        barra.setAutoReset(False)
        estado = {"feito": 0, "desistir": False}
        relogio = QTimer(barra)
        relogio.timeout.connect(lambda: barra.setValue(estado["feito"]))
        barra.canceled.connect(lambda: estado.update(desistir=True))
        relogio.start(150)
        barra.show()

        def andou(feito, total):
            estado["feito"] = min(100, feito * 100 // total) if total else 0
            return not estado["desistir"]

        def f(mandar):
            try:
                mandar(("baixou", atualizador.baixar(nova, andou)))
            except atualizador.ErroAtualizacao as e:
                mandar(("erro", str(e)))
            except Exception as e:
                mandar(("erro", "Não consegui baixar: %s" % e))
        self.fio.rodar(f)

    def _instalar(self, pacote):
        self.ocupado = False
        while autosalvar.outras_abertas(*(g.auto.base for g in self.janela.guias)):
            r = QMessageBox.question(self.janela, "JustiEditor", "Há outra janela do JustiEditor aberta. Salve e feche a "
                                     "outra, depois clique em Repetir.",
                                     QMessageBox.StandardButton.Retry | QMessageBox.StandardButton.Cancel)
            if r != QMessageBox.StandardButton.Retry:
                return
        if not self.janela.pode_fechar():
            return
        try:
            atualizador.aplicar(pacote)
        except (atualizador.ErroAtualizacao, OSError) as e:
            QMessageBox.warning(self.janela, "JustiEditor", str(e))
            return
        self.janela.encerrar()
        QApplication.exit(0)


def escolher_papel(janela):
    """Escolhe o timbrado das peças novas ou volta ao papel em branco."""
    tem = papel.modelo() != papel.BRANCO
    cx = QMessageBox(QMessageBox.Icon.NoIcon, "Papel timbrado",
                     "As peças novas saem no seu papel timbrado." if tem else "As peças novas saem em papel em branco.",
                     parent=janela)
    cx.setInformativeText("Escolha um .docx que tenha o timbre no cabeçalho. Só o cabeçalho e o rodapé são usados, o "
                          "texto dele não. O timbre aparece na folha, no .docx e no PDF.")
    novo = cx.addButton("Escolher .docx", QMessageBox.ButtonRole.AcceptRole)
    branco = cx.addButton("Papel em branco", QMessageBox.ButtonRole.ActionRole) if tem else None
    cx.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
    cx.exec()
    try:
        if cx.clickedButton() is novo:
            nome, _ = QFileDialog.getOpenFileName(janela, "Papel timbrado", str(janela._pasta()),
                                                  "Documento do Word (*.docx *.DOCX)")
            if not nome:
                return
            papel.escolher(nome)
        elif branco is not None and cx.clickedButton() is branco:
            papel.guardar()
        else:
            return
    except papel.ErroPapel as e:
        QMessageBox.warning(janela, "Papel timbrado", str(e))
        return
    except Exception as e:                          # nunca falhar calado
        QMessageBox.warning(janela, "Papel timbrado", "Não consegui trocar o papel timbrado: %s" % e)
        return
    if janela.doc.caminho is None and not janela.doc.texto.isModified():
        janela.carregar()                           # peça nova ainda vazia: já aparece no papel escolhido
        QMessageBox.information(janela, "Papel timbrado", "Pronto. A folha já está no papel escolhido, e as "
                                "próximas peças também sairão nele.")
    else:
        QMessageBox.information(janela, "Papel timbrado", "Pronto. O papel vale para as próximas peças. A que está "
                                "aberta fica como estava: clique em Nova peça para usar o papel escolhido.")
