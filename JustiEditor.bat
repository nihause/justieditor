@echo off
rem Sem trocar de pasta, para o arquivo passado como parametro continuar valendo
python -c "import PySide6, lxml, spylls" 2>nul || python -m pip install -r "%~dp0requirements.txt"
if errorlevel 1 (
  echo Nao consegui preparar o JustiEditor. Confira se o Python esta instalado.
  pause
  exit /b 1
)
start "" pythonw "%~dp0justieditor.py" %1
