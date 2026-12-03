@echo off
REM Yuna // Kampanionni ishga tushiradi (konsolsiz: pythonw).
REM Yagona kampanion: companion_desktop\companion.py (PySide6).
REM Bu skript scripts/ ichida - loyiha ildizi bittasi yoqarida.
cd /d "%~dp0.."
if exist venv\Scripts\activate.bat call venv\Scripts\activate.bat
start "" pythonw companion_desktop\companion.py
