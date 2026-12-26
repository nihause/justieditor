# JustiEditor

Editor simples de peças. Lê e salva `.docx`, gera PDF. Python com PySide6 e lxml.

- **Windows:** dois cliques em `JustiEditor.bat`
- **Linux:** `sh justieditor.sh`. Na primeira vez ele instala o que falta.

## Arquivos

| Arquivo | O que faz |
|---|---|
| `justieditor.py` | Tela, botões e atalhos |
| `documento.py` | Leitura e gravação do `.docx`, padrão de formatação |
| `pdf.py` | Geração do PDF |
| `modelo/` | `branco.docx`, o papel em branco que vem com o programa |
| `fontes/` | TeX Gyre Bonum, livre, usada onde não há Bookman Old Style |

O papel timbrado (`papel.py`) é escolhido na guia Arquivo e fica em `.justieditor/timbrado`, nunca no repositório.
Quem tem a Bookman Old Style pode copiar os `BOOKOS*.TTF` para `.justieditor/fontes`.

Antes de regravar um arquivo que já existia, o original é copiado para
`.justieditor/copias`, na pasta do usuário.

## Corretor, busca e salvamento automático

- `corretor.py`: sublinha erros. Botão direito mostra sugestões ou adiciona a palavra. F7 liga e desliga.
- `busca.py`: Ctrl+F localiza, Ctrl+H substitui.
- `autosalvar.py`: peça que já tem arquivo é salva até 30 segundos depois de cada mudança. Antes da primeira
  gravação o original vai para `copias`, e o botão Ver original abre essa cópia. Peça sem nome fica na recuperação.
- `unico.py`: só um JustiEditor por usuário. Quem abre depois entrega os arquivos ao que já está aberto, e cada
  peça vira uma guia (classe `Guia` em `justieditor.py`).
- `dicionario/`: dicionário VERO (Raimundo Santos Moura e colaboradores, LGPLv3/MPL) e `extras.txt`,
  com termos do escritório. As palavras que você adiciona ficam em `.justieditor/palavras.txt`.

## Tela e imagens

- `faixa.py`: abas do topo, ícones, paleta de cores e o estilo visual.
- `imagem.py`: leitura de imagens e janela de recorte. Imagem se insere pela aba Inserir, colando ou arrastando.
- `icones/`: ícone do programa em `.svg`, `.png` e `.ico`.

## Listas e tabelas

- `listas.py`: numeração no modelo do Word. Tab desce um nível, Shift+Tab sobe, Enter num item vazio sai da lista.
- `tabela.py`: operações de tabela. A aba Tabela aparece com o cursor dentro de uma. Tab passa de célula e cria
  linha no fim. Colar do Excel ou do Word cria tabela de verdade.
- Tabela dentro de tabela não é editável: aparece como caixa cinza e volta intacta para o arquivo.

## Programa

- `recentes.py`: a tela Recentes, com pastas e informações da peça.
- `janelas.py`: Sobre, seletor de tabela e chave de tema. `preferencias.py`: guarda tema e recentes em
  `.justieditor/config.json`.
- `registro.py`: mostra o JustiEditor em "Abrir com" do Windows. Para desfazer: `python registro.py remover`.

## IA

- `ia.py`: conversa com o CIA (`api/v1/chat.php`), regras padrão do Formalizar e conferência do resultado.
- `telas_ia.py`: Configurar IA (endereço, chave, modelo), Configurar Formalizar (regras) e a tela de antes e depois.
- Endereço, chave e regras ficam em `.justieditor/ia.json`. No Windows a chave é gravada cifrada.
- Corrigir conserta acento, ortografia e pontuação sem reescrever. Formalizar reescreve e também corrige.
- Vai um parágrafo por pedido. Nada entra na peça sem você aceitar.

## Versão e atualização

- `versao.py`: número da versão. `atualizador.py`: busca, confere e troca. `telas_atualizar.py`: as perguntas na tela.
- `ferramentas/empacotar.py`: monta o pacote do sistema em que roda. `instalador/`: instalador do Windows.
- `instalar.sh`: instalador do Linux e do Mac. `.github/workflows/versao.yml`: montagem, testes e publicação.
- `autoteste.py`: `JustiEditor --autoteste` confere o programa já empacotado.
