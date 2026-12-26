#!/bin/sh
# Na primeira vez cria um ambiente próprio e instala o que falta.
aqui="$(cd "$(dirname "$0")" && pwd)"
amb="$HOME/.justieditor/venv"
if ! "$amb/bin/python" -c "import PySide6, lxml, spylls" 2>/dev/null; then
    python3 -m venv "$amb" && "$amb/bin/pip" install -r "$aqui/requirements.txt" || {
        echo "Faltou algo. No Ubuntu/Debian: sudo apt install python3-venv"; exit 1; }
fi
# Põe o JustiEditor, com ícone, no menu de aplicativos.
menu="$HOME/.local/share/applications"
if [ ! -f "$menu/justieditor.desktop" ]; then
    mkdir -p "$menu" && printf '[Desktop Entry]\nType=Application\nName=JustiEditor\nComment=Editor de peças\nExec=sh "%s/justieditor.sh" %%f\nIcon=%s/icones/justieditor.png\nCategories=Office;\nMimeType=application/vnd.openxmlformats-officedocument.wordprocessingml.document;\n' "$aqui" "$aqui" > "$menu/justieditor.desktop"
fi
exec "$amb/bin/python" "$aqui/justieditor.py" "$@"
