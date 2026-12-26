# -*- coding: utf-8 -*-
"""Monta o pacote do sistema em que roda, na pasta pacotes/:  python ferramentas/empacotar.py

  Windows  JustiEditor-Windows-Setup.exe   (precisa do Inno Setup 6)
  Linux    JustiEditor-Linux-x86_64.tar.gz
  Mac      JustiEditor-Mac-arm64.dmg ou JustiEditor-Mac-x86_64.dmg

Precisa de: pip install -r requirements.txt pyinstaller pillow
"""
import os
import plistlib
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import atualizador  # noqa: E402
import versao  # noqa: E402

SAIDA, TRABALHO = RAIZ / "pacotes", RAIZ / "montagem"
NUMERO = "%s.%d" % (versao.VERSAO, versao.DIST)
LINUX = sys.platform.startswith("linux")


def rodar(*cmd):
    subprocess.run([str(x) for x in cmd], check=True, cwd=RAIZ)


def programa():
    dados = [("dicionario", "dicionario"), ("fontes", "fontes"), ("icones", "icones"),
             ("modelo/branco.docx", "modelo"), ("LICENCAS.txt", ".")]
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
           "--name", "justieditor" if LINUX else "JustiEditor", "--distpath", TRABALHO / "dist",
           "--workpath", TRABALHO / "obra", "--specpath", TRABALHO, "--exclude-module", "tkinter",
           "--icon", RAIZ / "icones" / ("justieditor.ico" if os.name == "nt" else "justieditor.png")]
    for origem, destino in dados:
        cmd += ["--add-data", "%s%s%s" % (RAIZ / origem, os.pathsep, destino)]
    if sys.platform == "darwin":
        cmd += ["--osx-bundle-identifier", "br.com.rodsoft.justieditor"]
    rodar(*cmd, RAIZ / "justieditor.py")
    # Trava: o timbrado de um escritório nunca pode ir num pacote público.
    for f in (TRABALHO / "dist").rglob("*"):
        if f.name.lower() in ("modelo.docx", "timbrado.png"):
            raise SystemExit("Timbrado dentro do pacote: %s" % f)


def iscc():
    achado = shutil.which("iscc")
    for base in ("ProgramFiles(x86)", "ProgramFiles"):
        c = Path(os.environ.get(base, "")) / "Inno Setup 6" / "ISCC.exe"
        achado = achado or (str(c) if c.is_file() else None)
    if not achado:
        raise SystemExit("Falta o Inno Setup 6.")
    return achado


def windows():
    rodar(iscc(), "/Qp", "/DVersao=" + versao.NOME_VERSAO, "/DNumero=" + NUMERO, "/DOrigem=%s" % (TRABALHO / "dist" / "JustiEditor"),
          "/DSaida=%s" % SAIDA, RAIZ / "instalador" / "justieditor.iss")


def linux(destino):
    with tarfile.open(destino, "w:gz") as t:
        t.add(TRABALHO / "dist" / "justieditor", "justieditor")


def mac(destino):
    app = TRABALHO / "dist" / "JustiEditor.app"
    info = app / "Contents" / "Info.plist"
    d = plistlib.loads(info.read_bytes())
    d.update(CFBundleShortVersionString=NUMERO, CFBundleVersion=NUMERO, NSHighResolutionCapable=True,
             CFBundleDevelopmentRegion="pt_BR", CFBundleDocumentTypes=[{
                 "CFBundleTypeName": "Documento do Word", "CFBundleTypeRole": "Editor", "LSHandlerRank": "Alternate",
                 "LSItemContentTypes": ["org.openxmlformats.wordprocessingml.document"]}])
    info.write_bytes(plistlib.dumps(d))
    rodar("codesign", "--force", "--deep", "--sign", "-", app)
    rodar("codesign", "--verify", "--deep", app)
    disco = TRABALHO / "disco"
    disco.mkdir()
    rodar("ditto", app, disco / "JustiEditor.app")
    os.symlink("/Applications", disco / "Applications")
    rodar("hdiutil", "create", "-volname", "JustiEditor", "-srcfolder", disco, "-ov", "-format", "UDZO", destino)


if __name__ == "__main__":
    shutil.rmtree(TRABALHO, ignore_errors=True)
    SAIDA.mkdir(exist_ok=True)
    programa()
    pacote = SAIDA / atualizador.nome_pacote()
    windows() if os.name == "nt" else (mac if sys.platform == "darwin" else linux)(pacote)
    print("%s  %.1f MB" % (pacote, pacote.stat().st_size / 1e6))
