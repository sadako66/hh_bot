@echo off
REM Лаунчер hh_bot без консольного окна.
REM Двойной клик по этому файлу запускает GUI как обычное приложение.

cd /d "%~dp0"

REM pythonw.exe — Python-интерпретатор БЕЗ открытия консоли.
REM start "" — нужен, чтобы текущее окно cmd сразу закрылось.
start "" "%~dp0venv\Scripts\pythonw.exe" "%~dp0gui.py"
