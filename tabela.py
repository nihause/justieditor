# -*- coding: utf-8 -*-
"""Operações de tabela. Cada função recebe um cursor e trabalha na tabela onde ele está."""
from PySide6.QtGui import QTextBlockFormat, QTextCharFormat, QTextCursor, QTextLength

import documento as dx

MARGEM = {"top": 40, "left": 108, "bottom": 40, "right": 108}
MINIMO = 284            # meio centímetro
CABECALHO = "E7ECF3"


def util(doc):
    return doc.largura - doc.margens["left"] - doc.margens["right"]


def celulas(c):
    """Células sob a seleção (ou a do cursor), sem repetir as mescladas."""
    t = c.currentTable()
    if t is None:
        return []
    if c.hasComplexSelection():
        r, nr, k, nk = c.selectedTableCells()
    else:
        x = t.cellAt(c)
        r, nr, k, nk = x.row(), 1, x.column(), 1
    achadas = []
    for i in range(r, r + nr):
        for j in range(k, k + nk):
            x = t.cellAt(i, j)
            if (x.row() == i or i == r) and (x.column() == j or j == k):
                achadas.append(x)
    return achadas


def _blocos(cel):
    b = cel.firstCursorPosition().block()
    while b.isValid() and b.position() <= cel.lastPosition():
        yield b
        b = b.next()


def _preparar(cel, alinhamento=None):
    """Deixa uma célula recém-criada com parágrafo simples e a letra do escritório."""
    fp, fr = dx.estilo_padrao("celula")
    if alinhamento:
        fp.setAlignment(alinhamento)
    c = cel.firstCursorPosition()
    c.setBlockFormat(fp)
    dx.marcar(c, fr, cel)


def nova(c, doc, linhas, colunas, larguras=None):
    """Cria a tabela e devolve. O cursor termina no parágrafo depois dela."""
    if c.currentTable() is not None:                # sem tabela dentro de tabela
        c.setPosition(c.currentTable().lastPosition() + 1)
    b = c.block()
    if b.text():
        c.movePosition(QTextCursor.MoveOperation.EndOfBlock)
    else:
        antes = b.previous()
        if antes.isValid() and QTextCursor(antes).currentTable() is None and not antes.blockFormat().property(dx.P_FALSO):
            c.setPosition(b.position())
            c.deletePreviousChar()
        elif not antes.isValid() or QTextCursor(antes).currentTable() is None:
            # Entre duas tabelas o parágrafo vazio fica de verdade, senão o Word junta as duas.
            fp, fr = dx.formato_falso()
            fp.setPageBreakPolicy(b.blockFormat().pageBreakPolicy())
            c.setBlockFormat(fp)
            c.setBlockCharFormat(fr)
    larguras = larguras or [util(doc) // colunas] * colunas
    f = dx.formato_tabela(larguras)
    f.setProperty(dx.P_BORDA, 1)
    f.setBottomMargin(dx.px(200))
    t = c.insertTable(linhas, colunas, f)
    for i in range(linhas):
        for j in range(colunas):
            dx.por_celula(t.cellAt(i, j), dx.formato_celula(dict.fromkeys(dx.LADOS, True), MARGEM))
            _preparar(t.cellAt(i, j))
    c.setPosition(t.lastPosition() + 1)
    if not c.block().text():
        fp, fr = dx.estilo_padrao()
        fp.setTopMargin(dx.px(200))
        c.setBlockFormat(fp)
        c.setBlockCharFormat(fr)
    return t


def por_larguras(t, larg):
    f = t.format()
    f.setColumnWidthConstraints([QTextLength(QTextLength.Type.FixedLength, dx.px(x)) for x in larg])
    t.setFormat(f)


def _escalar(larg, total):
    s = sum(larg)
    return [max(MINIMO, int(x * total / s)) for x in larg]


def linha(c, abaixo):
    t = c.currentTable()
    cel = t.cellAt(c)
    ref = cel.row()
    pos = cel.row() + cel.rowSpan() if abaixo else cel.row()
    al = [t.cellAt(ref, j).firstCursorPosition().blockFormat().alignment() for j in range(t.columns())]
    fundos = [t.cellAt(ref, j).format() for j in range(t.columns())]
    t.insertRows(pos, 1) if pos < t.rows() else t.appendRows(1)
    for j in range(t.columns()):
        x = t.cellAt(pos, j)
        if x.row() == pos and x.column() == j:
            f = fundos[j]
            if ref < t.format().headerRowCount() and abaixo:     # linha comum não herda a cara do cabeçalho
                dx.pintar(f, None)
            f.setProperty(dx.P_LINHA, "")
            dx.por_celula(x, f)
            _preparar(x, al[j] if ref >= t.format().headerRowCount() or not abaixo else None)
    c.setPosition(t.cellAt(pos, min(cel.column(), t.columns() - 1)).firstPosition())


def coluna(c, direita):
    t = c.currentTable()
    cel = t.cellAt(c)
    larg = dx.larguras(t)
    total, pos = sum(larg), cel.column() + cel.columnSpan() if direita else cel.column()
    ref, formatos = cel.column(), []
    for i in range(t.rows()):
        formatos.append(t.cellAt(i, ref).format())
    t.insertColumns(pos, 1) if pos < t.columns() else t.appendColumns(1)
    larg.insert(pos, total // len(larg))
    por_larguras(t, _escalar(larg, total))
    for i in range(t.rows()):
        x = t.cellAt(i, pos)
        if x.row() == i and x.column() == pos:
            dx.por_celula(x, formatos[i])
            _preparar(x)
    c.setPosition(t.cellAt(cel.row(), pos).firstPosition())


def excluir_linhas(c):
    t, cs = c.currentTable(), celulas(c)
    a, b = min(x.row() for x in cs), max(x.row() + x.rowSpan() for x in cs)
    if b - a >= t.rows():
        return excluir(c)
    f = t.format()
    if a < f.headerRowCount():
        f.setHeaderRowCount(0)
        t.setFormat(f)
    t.removeRows(a, b - a)


def excluir_colunas(c):
    t, cs = c.currentTable(), celulas(c)
    a, b = min(x.column() for x in cs), max(x.column() + x.columnSpan() for x in cs)
    if b - a >= t.columns():
        return excluir(c)
    larg = dx.larguras(t)
    total = sum(larg)
    t.removeColumns(a, b - a)
    por_larguras(t, _escalar(larg[:a] + larg[b:], total))


def excluir(c):
    t = c.currentTable()
    pos = t.firstPosition() - 1
    t.removeRows(0, t.rows())
    c.setPosition(max(0, min(pos, c.document().characterCount() - 1)))
    if c.blockFormat().property(dx.P_FALSO):        # volta a ser um parágrafo de verdade
        fp, fr = dx.estilo_padrao()
        c.setBlockFormat(fp)
        c.setBlockCharFormat(fr)


def mesclar(c):
    if c.hasComplexSelection():
        c.currentTable().mergeCells(c)


def dividir(c):
    t = c.currentTable()
    x = t.cellAt(c)
    r, k, nr, nk, f = x.row(), x.column(), x.rowSpan(), x.columnSpan(), x.format()
    if nr * nk == 1:
        return
    t.splitCell(r, k, 1, 1)
    for i in range(r, r + nr):
        for j in range(k, k + nk):
            if (i, j) != (r, k):
                dx.por_celula(t.cellAt(i, j), f)
                _preparar(t.cellAt(i, j))


def bordas(c, ligar):
    t = c.currentTable()
    f = t.format()
    f.setProperty(dx.P_BORDA, 1 if ligar else 0)
    t.setFormat(f)
    for i in range(t.rows()):
        for j in range(t.columns()):
            x = t.cellAt(i, j)
            if x.row() == i and x.column() == j:
                cf = x.format().toTableCellFormat()
                for lado in dx.LADOS:
                    dx.borda(cf, lado, 1.0 if ligar else 0)
                dx.por_celula(x, cf)


def fundo(c, cor):
    for x in celulas(c):
        f = x.format()
        dx.pintar(f, cor)
        dx.por_celula(x, f)


def cabecalho(c):
    """Liga ou desliga a primeira linha como cabeçalho, que se repete quando a tabela muda de página."""
    t = c.currentTable()
    f = t.format()
    ligar = not f.headerRowCount()
    f.setHeaderRowCount(1 if ligar else 0)
    t.setFormat(f)
    peso, bloco = QTextCharFormat(), QTextBlockFormat()
    peso.setFontWeight(700 if ligar else 400)
    bloco.setAlignment(dx.ALINHA["center" if ligar else "left"])
    for j in range(t.columns()):
        x = t.cellAt(0, j)
        cf = x.format()
        dx.pintar(cf, CABECALHO if ligar else None)
        dx.por_celula(x, cf)
        k = x.firstCursorPosition()
        k.setPosition(x.lastPosition(), QTextCursor.MoveMode.KeepAnchor)
        k.mergeCharFormat(peso)
        k.mergeBlockCharFormat(peso)
        k.mergeBlockFormat(bloco)


def largura(c, doc, twips):
    """Largura da coluna do cursor. O espaço sai da vizinha ou, na última, da tabela."""
    t = c.currentTable()
    arrastar(t, doc, t.cellAt(c).column() + t.cellAt(c).columnSpan() - 1, twips, True)


def arrastar(t, doc, i, valor, absoluto=False):
    larg = dx.larguras(t)
    d = valor - larg[i] if absoluto else valor
    if i + 1 < len(larg):
        d = max(MINIMO - larg[i], min(d, larg[i + 1] - MINIMO))
        larg[i + 1] -= d
    else:
        d = max(MINIMO - larg[i], min(d, util(doc) + 216 - sum(larg)))
    larg[i] += d
    por_larguras(t, larg)


def igualar(c):
    t = c.currentTable()
    larg = dx.larguras(t)
    por_larguras(t, [sum(larg) // len(larg)] * len(larg))


def vizinha(c, volta=False):
    """Tab: vai para a próxima célula e cria linha no fim da tabela."""
    t = c.currentTable()
    x = t.cellAt(c)
    if volta:
        if x.firstPosition() > t.firstPosition():
            y = QTextCursor(c.document())
            y.setPosition(x.firstPosition() - 1)
            c.setPosition(t.cellAt(y).firstPosition())
        return
    if x.lastPosition() >= t.lastPosition():
        linha(c, True)
        c.setPosition(t.cellAt(t.rows() - 1, 0).firstPosition())
    else:
        c.setPosition(x.lastPosition() + 1)
