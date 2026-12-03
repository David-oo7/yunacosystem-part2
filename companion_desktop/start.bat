@echo off
cd /d "%~dp0"
set PY=python
where python >nul 2>nul || set PY=py
%PY% -c "import PySide6" >nul 2>nul || %PY% -m pip install -r requirements.txt
start "" %PY%w companion.py
