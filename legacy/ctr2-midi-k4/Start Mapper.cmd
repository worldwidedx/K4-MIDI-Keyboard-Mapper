@echo off
setlocal
cd /d "%~dp0" || goto missing
if not exist "requirements.txt" goto missing
if not exist "manager.py" goto missing
if not exist "remote_admin.py" goto missing
if /i "%~1"=="--check-package" exit /b 0
if exist ".venv\Scripts\python.exe" goto dependencies
python -c "import sys; raise SystemExit(sys.version_info < (3, 9))" >nul 2>nul
if errorlevel 1 (
    py -3 -m venv .venv
) else (
    python -m venv .venv
)
if errorlevel 1 goto failed

:dependencies
".venv\Scripts\python.exe" -c "import paramiko, reportlab" >nul 2>nul
if not errorlevel 1 goto start
echo Installing the mapper's local dependencies from PyPI...
".venv\Scripts\python.exe" -m pip --disable-pip-version-check install -r "%~dp0requirements.txt"
if errorlevel 1 goto failed

:start
".venv\Scripts\python.exe" manager.py
if errorlevel 1 goto failed
exit /b 0

:missing
echo The mapper's files are missing from this folder.
echo Right-click the ZIP, select Extract All, then run Start Mapper.cmd from the extracted folder.
if /i not "%~1"=="--check-package" pause
exit /b 2

:failed
echo The mapper could not start. Check the message above and verify Python 3 is installed.
pause
exit /b 1
