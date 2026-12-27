@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv-build\Scripts\python.exe" (
  py -3.13 -m venv .venv-build
  if errorlevel 1 goto fail
)
".venv-build\Scripts\python.exe" -m pip install -r requirements-build.txt
if errorlevel 1 goto fail
".venv-build\Scripts\python.exe" packaging_win\build.py
if errorlevel 1 goto fail
echo Done. See release folder.
pause
exit /b 0
:fail
echo Build failed. Check the error above.
pause
exit /b 1
