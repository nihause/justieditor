# -*- coding: utf-8 -*-
"""Um JustiEditor só por usuário. Quem abre depois entrega os arquivos ao que já está aberto e sai."""
import hashlib
import json
import os
import time
from pathlib import Path

from PySide6.QtCore import QLockFile
from PySide6.QtNetwork import QLocalServer, QLocalSocket

PASTA = Path.home() / ".justieditor"
CANAL = "JustiEditor-" + hashlib.sha256(str(PASTA).encode("utf-8")).hexdigest()[:16]
MAIOR = 1 << 20


def _entregar(arquivos):
    """True quando o outro confirma que recebeu."""
    s = QLocalSocket()
    s.connectToServer(CANAL)
    if not s.waitForConnected(500):
        return False
    if os.name == "nt":                             # deixa a outra janela vir para a frente
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    s.write(json.dumps(arquivos).encode("utf-8") + b"\0")
    s.waitForBytesWritten(2000)
    return s.waitForReadyRead(8000) and s.readAll().data() == b"ok"


def entrar(arquivos, espera=20):
    """("primeiro", trava), ("entregue", None) ou ("mudo", None) se o outro não responde."""
    try:
        PASTA.mkdir(parents=True, exist_ok=True)
    except OSError:
        return "primeiro", None
    trava = QLockFile(str(PASTA / "unico.lock"))
    trava.setStaleLockTime(0)                       # só vale enquanto o programa dono existir
    fim = time.monotonic() + espera
    while True:
        if trava.tryLock(0):
            return "primeiro", trava
        if trava.error() != QLockFile.LockError.LockFailedError:
            return "primeiro", None                 # sem permissão na pasta: abre assim mesmo
        if _entregar(arquivos):
            return "entregue", None
        if time.monotonic() > fim:
            return "mudo", None
        time.sleep(0.2)                             # o outro ainda está abrindo


def atender(pai, receber):
    """receber(lista de arquivos) é chamada a cada vez que alguém tenta abrir outro JustiEditor."""
    servidor = QLocalServer(pai)
    servidor.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not servidor.listen(CANAL):
        QLocalServer.removeServer(CANAL)            # sobra de um fechamento forçado, no Linux e no Mac
        servidor.listen(CANAL)

    def chegou():
        while servidor.hasPendingConnections():
            _ouvir(servidor.nextPendingConnection(), receber)
    servidor.newConnection.connect(chegou)
    return servidor


def _ouvir(s, receber):
    dados = bytearray()

    def ler():
        dados.extend(s.readAll().data())
        if len(dados) > MAIOR:
            s.abort()
        elif dados.endswith(b"\0"):
            try:
                nomes = json.loads(dados[:-1].decode("utf-8"))
            except ValueError:
                nomes = None
            dados.clear()
            if isinstance(nomes, list):
                s.write(b"ok")
                s.flush()
                receber([x for x in nomes if isinstance(x, str) and x])
    s.readyRead.connect(ler)
    s.disconnected.connect(s.deleteLater)
    ler()
