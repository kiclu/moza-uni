@echo off
REM Windowless launch. Quit from the tray icon.
cd /d "%~dp0"

where pyw >nul 2>nul
if %errorlevel%==0 (
    start "" pyw -m mozauni
    goto :eof
)

where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw -m mozauni
    goto :eof
)

echo Could not find pyw or pythonw.
pause
