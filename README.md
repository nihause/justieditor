# JustiEditor

Editor de peças jurídicas, simples, para Windows, Linux e Mac. Abre e salva `.docx`, gera PDF e já começa no padrão
da peça: Bookman Old Style 12, entrelinha 1,5, justificado. Feito pela [RODSOFT](https://rodsoft.com.br/produto/justieditor).

## Instalar

### Windows 10 ou 11

Baixe o [JustiEditor-Windows-Setup.exe](https://github.com/nihause/justieditor/releases/latest/download/JustiEditor-Windows-Setup.exe)
e siga Avançar, Avançar, Concluir. Não pede administrador. Se o Windows avisar que o editor é desconhecido, clique em
**Mais informações** e em **Executar assim mesmo**.

### Linux

Abra o terminal, ou no VS Code o menu **Terminal > Novo terminal**, cole e aperte Enter:

```bash
curl -fsSL https://rodsoft.com.br/instalar/justieditor | sh
```

O instalador descobre o sistema, baixa o pacote certo, confere o arquivo, instala na sua pasta de usuário e cria o
atalho no menu. Serve para Ubuntu 22.04, Debian 12, Fedora 36 ou mais novos, em processador Intel ou AMD de 64 bits.

### Mac

O mesmo comando funciona no Terminal do Mac e já escolhe entre chip Apple e Intel. Se preferir o instalador:

- [Chip Apple (M1 ou mais novo)](https://github.com/nihause/justieditor/releases/latest/download/JustiEditor-Mac-arm64.dmg)
- [Intel](https://github.com/nihause/justieditor/releases/latest/download/JustiEditor-Mac-x86_64.dmg)

Abra o `.dmg` e arraste o JustiEditor para Aplicativos. Na primeira vez o Mac bloqueia, porque o programa ainda não tem
a assinatura da Apple: vá em **Ajustes do Sistema > Privacidade e Segurança** e clique em **Abrir Mesmo Assim**.

## Atualizar

O programa procura versão nova ao abrir e pergunta antes de instalar. Para procurar na hora: guia **Arquivo**, botão
**Atualizar**. Peças, preferências, timbrado e chave da IA ficam em `.justieditor`, na pasta do usuário, e não são tocados.

## Desinstalar

- Windows: Configurações > Aplicativos > JustiEditor.
- Linux: `rm -rf ~/.local/share/justieditor ~/.local/bin/justieditor ~/.local/share/applications/justieditor.desktop`
- Mac: arraste o JustiEditor de Aplicativos para o Lixo.

## Rodar pelas fontes

```bash
git clone https://github.com/nihause/justieditor.git
cd justieditor
sh justieditor.sh
```

No Windows, dois cliques em `JustiEditor.bat` (precisa do Python 3.11 ou mais novo). O que cada arquivo faz está em
[LEIA-ME.md](LEIA-ME.md).

## Publicar uma versão

1. Aumente `DIST` (ou `VERSAO`) em `versao.py` e escreva o que mudou em `NOVIDADES.md`.
2. Faça o commit e envie a etiqueta com o mesmo número:

```bash
git commit -am "JustiEditor 0.86 dist 2"
git tag v0.86-d2
git push origin main v0.86-d2
```

O GitHub monta e testa os quatro pacotes e publica a versão. Se algum teste falhar, nada é publicado. Quem já tem o
programa recebe o aviso sozinho.

## Licenças

Os componentes livres usados estão em [LICENCAS.txt](LICENCAS.txt). © RODSOFT.
