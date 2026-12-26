#!/bin/sh
# Instala ou atualiza o JustiEditor no Linux e no Mac, sem pedir administrador:
#   curl -fsSL https://rodsoft.com.br/instalar/justieditor | sh
# Descobre o sistema e o processador, baixa o pacote certo do GitHub e confere antes de instalar.
# Para instalar um pacote já baixado:  sh instalar.sh --arquivo JustiEditor-Linux-x86_64.tar.gz
set -eu

principal() {
    base="https://github.com/nihause/justieditor/releases/latest/download"
    parar() { echo "Erro: $*" >&2; exit 1; }

    case "$(uname -m)" in
        x86_64|amd64) maquina=x86_64 ;;
        arm64|aarch64) maquina=arm64 ;;
        *) parar "este processador ($(uname -m)) ainda não tem versão do JustiEditor." ;;
    esac
    case "$(uname -s)" in
        Linux) sistema=Linux; pacote="JustiEditor-Linux-$maquina.tar.gz"
               [ $maquina = x86_64 ] || parar "no Linux só há versão para processadores Intel e AMD de 64 bits." ;;
        Darwin) sistema=Mac
                # Terminal emulado num Mac com chip Apple diz x86_64: vale o chip de verdade
                [ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" = 1 ] && maquina=arm64
                pacote="JustiEditor-Mac-$maquina.dmg" ;;
        *) parar "no Windows, baixe o instalador em https://rodsoft.com.br/produto/justieditor" ;;
    esac
    echo "Sistema: $sistema $maquina"

    temp="$(mktemp -d)"; trap 'rm -rf "$temp"' EXIT
    if [ "${1:-}" = "--arquivo" ]; then
        cp "$2" "$temp/$pacote"
    else
        command -v curl >/dev/null || parar "falta o curl. No Ubuntu e Debian: sudo apt install curl"
        echo "Baixando $pacote..."
        curl -fL --progress-bar -o "$temp/$pacote" "$base/$pacote" || parar "não consegui baixar. Confira a internet."
        curl -fsSL -o "$temp/somas" "$base/SHA256SUMS.txt" || parar "não consegui baixar a soma de verificação."
        certa="$(awk -v n="$pacote" '$2==n {print $1}' "$temp/somas")"
        if command -v sha256sum >/dev/null; then feita="$(sha256sum "$temp/$pacote" | cut -d' ' -f1)"
        else feita="$(shasum -a 256 "$temp/$pacote" | cut -d' ' -f1)"; fi
        [ -n "$certa" ] && [ "$certa" = "$feita" ] || parar "o arquivo baixado não confere com o publicado. Nada foi instalado."
        echo "Arquivo conferido."
    fi
    if pgrep -x justieditor >/dev/null 2>&1 || pgrep -x JustiEditor >/dev/null 2>&1; then
        parar "o JustiEditor está aberto. Salve, feche e rode de novo."
    fi

    if [ $sistema = Mac ]; then
        lugar=/Applications; [ -w $lugar ] || { lugar="$HOME/Applications"; mkdir -p "$lugar"; }
        mkdir "$temp/disco"
        hdiutil attach -quiet -nobrowse -readonly -mountpoint "$temp/disco" "$temp/$pacote"
        rm -rf "$lugar/JustiEditor.app.novo"
        ditto "$temp/disco/JustiEditor.app" "$lugar/JustiEditor.app.novo" || { hdiutil detach -quiet "$temp/disco"; parar "falha ao copiar."; }
        hdiutil detach -quiet "$temp/disco"
        rm -rf "$lugar/JustiEditor.app"; mv "$lugar/JustiEditor.app.novo" "$lugar/JustiEditor.app"
        "$lugar/JustiEditor.app/Contents/MacOS/JustiEditor" --versao >/dev/null || parar "o programa não abriu neste Mac."
        echo "Pronto. O JustiEditor está em $lugar. Abra pelo Launchpad."
        return
    fi

    lugar="$HOME/.local/share/justieditor"
    mkdir -p "$HOME/.local/share/applications" "$HOME/.local/bin"
    rm -rf "$lugar.novo"; mkdir "$lugar.novo"
    tar -xzf "$temp/$pacote" -C "$lugar.novo" --strip-components=1
    "$lugar.novo/justieditor" --versao >/dev/null 2>"$temp/erro" || {
        # O Qt usa bibliotecas de tela que alguns sistemas enxutos não trazem
        cat "$temp/erro" >&2
        if command -v apt-get >/dev/null; then
            echo "Faltam bibliotecas do sistema. Vou instalar, e ele pode pedir a sua senha."
            sudo apt-get install -y libegl1 libgl1 libopengl0 libfontconfig1 libdbus-1-3 libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0
        elif command -v dnf >/dev/null; then
            echo "Faltam bibliotecas do sistema. Vou instalar, e ele pode pedir a sua senha."
            sudo dnf install -y mesa-libEGL mesa-libGL libglvnd-opengl fontconfig dbus-libs libxkbcommon libxkbcommon-x11 xcb-util-cursor
        fi
        "$lugar.novo/justieditor" --versao >/dev/null || { rm -rf "$lugar.novo"; parar "o programa não abriu. Precisa de Ubuntu 22.04, Debian 12, Fedora 36 ou mais novo."; }
    }
    rm -rf "$lugar"; mv "$lugar.novo" "$lugar"
    ln -sf "$lugar/justieditor" "$HOME/.local/bin/justieditor"
    cat > "$HOME/.local/share/applications/justieditor.desktop" <<FIM
[Desktop Entry]
Type=Application
Name=JustiEditor
Comment=Editor de peças jurídicas
Exec="$lugar/justieditor" %f
Icon=$lugar/_internal/icones/justieditor.png
Terminal=false
Categories=Office;WordProcessor;
MimeType=application/vnd.openxmlformats-officedocument.wordprocessingml.document;
StartupWMClass=justieditor
FIM
    update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
    echo "Pronto. Abra o JustiEditor pelo menu de aplicativos ou com: $lugar/justieditor"
}

principal "$@"      # só começa depois de baixado por inteiro
