# -*- coding: utf-8 -*-
"""Salvamento automático.

Peça que já tem arquivo é regravada até 30 segundos depois de cada mudança. Antes da primeira
gravação da sessão o original vai para a pasta copias (Documento.salvar faz isso), então quem abriu
uma peça antiga só para servir de base não perde a antiga. Peça sem nome, ou arquivo que outro
programa mudou ou prendeu, fica numa cópia de recuperação à parte.
"""
import json
import time
import uuid
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, QTimer, Signal

PASTA = Path.home() / ".justieditor" / "recuperacao"
PAUSA, MAXIMO = 4, 30       # cópia de recuperação: após 4 s sem digitar, ou no máximo a cada 30 s
INTERVALO = 30              # o arquivo da peça: 30 s depois da mudança


def _trava(base):
    t = QLockFile(str(base.with_suffix(".lock")))
    t.setStaleLockTime(0)   # só considera abandonada se o programa dono não existe mais
    return t


class AutoSalvar(QObject):
    avisou = Signal(str)

    def __init__(self):
        super().__init__()
        PASTA.mkdir(parents=True, exist_ok=True)
        self.base = PASTA / uuid.uuid4().hex
        self.trava = _trava(self.base)
        self.trava.tryLock(0)
        self.doc, self.desde, self.revisao = None, None, None
        self.relogio = QTimer(self)
        self.relogio.setSingleShot(True)
        self.relogio.timeout.connect(self.copiar)
        self.no_arquivo = QTimer(self)
        self.no_arquivo.setSingleShot(True)
        self.no_arquivo.timeout.connect(self._na_hora)
        self.tecla, self.adiado = 0.0, 0

    def usar(self, doc):
        self.limpar()
        self.doc = doc
        self.revisao = doc.texto.revision()
        doc.texto.contentsChanged.connect(self._mudou)

    def _mudou(self):
        if self.doc is None or not self.doc.texto.isModified() or self.doc.texto.revision() == self.revisao:
            return
        agora = self.tecla = time.monotonic()
        self.desde = self.desde or agora
        if self.doc.caminho and not self.no_arquivo.isActive():
            self.no_arquivo.start(INTERVALO * 1000)
        if not self.relogio.isActive() or agora - self.desde < MAXIMO - PAUSA:
            self.relogio.start(PAUSA * 1000)

    def _na_hora(self):
        if time.monotonic() - self.tecla < 0.7 and self.adiado < 8:
            self.adiado += 1                        # espera uma pausa na digitação, por poucos segundos
            self.no_arquivo.start(1000)
            return
        self.adiado = 0
        self.gravar()

    def copiar(self):
        """Só a cópia de recuperação, para o caso de queda antes dos 30 segundos."""
        self.gravar(False)

    def gravar(self, no_arquivo=True):
        self.desde = None
        d = self.doc
        if d is None or not d.texto.isModified():
            return
        self.revisao = d.texto.revision()
        hora = datetime.now().strftime("%H:%M")
        motivo = ""
        if d.caminho and no_arquivo:
            if d._mtime is None:                    # recuperada de uma queda: quem decide é o usuário
                motivo = " Clique em Salvar para gravar no arquivo."
            elif d.mudou_fora():
                motivo = " O arquivo foi alterado por outro programa e não foi sobrescrito."
            else:
                try:
                    d.salvar(d.caminho)
                    self.limpar()
                    self.avisou.emit("Salvo automaticamente às %s" % hora)
                    return
                except OSError:
                    motivo = " O arquivo está aberto em outro programa."
                    self.no_arquivo.start(INTERVALO * 1000)     # tenta de novo sozinho
        try:
            d.gravar(self.base.with_suffix(".docx"))
            self.base.with_suffix(".json").write_text(json.dumps(
                {"original": str(d.caminho) if d.caminho else None, "hora": time.time()}), encoding="utf-8")
            if motivo or not d.caminho:
                self.avisou.emit("Cópia de segurança às %s.%s" % (hora, motivo or " A peça ainda não tem nome."))
        except OSError as e:
            self.avisou.emit("Não consegui guardar a cópia de recuperação: %s" % e)

    def limpar(self):
        self.relogio.stop()
        self.no_arquivo.stop()
        self.desde = None
        apagar(self.base)

    def encerrar(self):
        self.limpar()
        self.doc = None
        self.trava.unlock()


def apagar(base):
    for ext in (".docx", ".json"):
        base.with_suffix(ext).unlink(missing_ok=True)


def outras_abertas(*minhas):
    """Quantas peças estão abertas em outro JustiEditor. minhas = as deste."""
    n, minhas = 0, {x.name for x in minhas}
    for f in PASTA.glob("*.lock"):
        if f.stem not in minhas:
            t = _trava(f)
            if t.tryLock(0):
                t.unlock()
            else:
                n += 1
    return n


def pendentes():
    """Cópias deixadas por uma sessão que caiu: [(base, original, hora)], mais novas primeiro."""
    achados = []
    for j in PASTA.glob("*.json"):
        base = j.with_suffix("")
        t = _trava(base)
        if not t.tryLock(0):
            continue                                # é de outra janela ainda aberta
        t.unlock()
        try:
            d = json.loads(j.read_text(encoding="utf-8"))
            if base.with_suffix(".docx").exists():
                achados.append((base, d.get("original"), float(d.get("hora", 0))))
        except (OSError, ValueError):
            continue
    return sorted(achados, key=lambda x: -x[2])
