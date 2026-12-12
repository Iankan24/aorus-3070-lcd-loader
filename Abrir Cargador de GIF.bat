@echo off
set "PYW=%LOCALAPPDATA%\Python\pythoncore-3.12-64\pythonw.exe"
if not exist "%PYW%" set "PYW=pythonw.exe"
cd /d "%~dp0"
if "%~1"=="" (
    start "" "%PYW%" "%~dp0app.pyw"
) else (
    start "" "%PYW%" "%~dp0app.pyw" "%~1"
)
