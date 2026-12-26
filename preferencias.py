# -*- coding: utf-8 -*-
"""Preferências do usuário: tema e arquivos recentes, em .justieditor/config.json."""
import json
import os
import time
from pathlib import Path

ARQUIVO = Path.home() / ".justieditor" / "config.json"
MAXIMO = 200


def ler():
    try:
        d = json.loads(ARQUIVO.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def mudar(**valores):
    """Relê antes de gravar, porque pode haver outra janela aberta."""
    d = {**ler(), **valores}
    try:
        ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
        tmp = ARQUIVO.with_suffix(".%d.tmp" % os.getpid())
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, ARQUIVO)
    except OSError:
        pass                                        # preferência perdida não pode atrapalhar a peça


def recentes():
    return [x for x in ler().get("recentes", []) if isinstance(x, dict) and x.get("arquivo")]


def _igual(a, b):
    return os.path.normcase(a) == os.path.normcase(b)


def lembrar(caminho, paginas=0):
    c = str(Path(caminho).absolute())
    lista = recentes()
    velho = next((x for x in lista if _igual(x["arquivo"], c)), {})
    novo = {"arquivo": c, "quando": time.time(), "paginas": paginas, "fixado": bool(velho.get("fixado"))}
    try:
        novo["alterado"] = os.path.getmtime(c)      # diz se a contagem de páginas ainda vale
    except OSError:
        pass
    lista = [novo] + [x for x in lista if not _igual(x["arquivo"], c)]
    mudar(recentes=[x for n, x in enumerate(lista) if n < MAXIMO or x.get("fixado")])


def fixar(caminho):
    """Fixa ou solta."""
    mudar(recentes=[{**x, "fixado": not x.get("fixado")} if _igual(x["arquivo"], caminho) else x for x in recentes()])


def esquecer(caminho=None):
    """Tira uma peça da lista ou, sem caminho, todas as que não estão fixadas."""
    mudar(recentes=[x for x in recentes() if (not _igual(x["arquivo"], caminho) if caminho else x.get("fixado"))])
