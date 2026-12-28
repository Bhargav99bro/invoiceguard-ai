@echo off
cd /d "%~dp0"
echo InvoiceGuard AI - local invoice review
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 goto fail
)
".venv\Scripts\python.exe" -c "import sklearn,pypdf" >nul 2>&1
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto fail
)
".venv\Scripts\python.exe" -m invoiceguard --open
if errorlevel 1 goto fail
exit /b 0
:fail
echo Setup or launch failed. See README.md. Verify Python 3.10-3.13 is installed.
pause
exit /b 1
