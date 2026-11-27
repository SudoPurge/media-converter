@echo off
cd /d "%~dp0"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --windowed --name "MediaConverter" ^
  --add-data "app;app" ^
  main.py
echo.
echo Build concluido. Saida em dist\MediaConverter\
pause