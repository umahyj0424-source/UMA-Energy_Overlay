@echo off
setlocal
cd /d "%~dp0"
echo UTL Energy Overlay - setup
if exist ".venv\Scripts\python.exe" goto deps
where py >nul 2>nul
if errorlevel 1 goto try_python
py -3.13 -m venv .venv
if not errorlevel 1 goto deps
py -3 -m venv .venv
if not errorlevel 1 goto deps
:try_python
python -m venv .venv
if errorlevel 1 goto fail
:deps
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -c "from energy_core import find_tesseract; import sys; sys.exit(0 if find_tesseract() else 1)"
if not errorlevel 1 goto ready
echo.
echo Tesseract OCR is required.
where winget >nul 2>nul
if errorlevel 1 goto manual
choice /C YN /M "Install Tesseract OCR with winget now"
if errorlevel 2 goto manual
winget install --id UB-Mannheim.TesseractOCR --exact
if errorlevel 1 goto manual
".venv\Scripts\python.exe" -c "from energy_core import find_tesseract; import sys; sys.exit(0 if find_tesseract() else 1)"
if not errorlevel 1 goto ready
:manual
echo.
echo Please install Tesseract OCR (English data included).
echo Default location: C:\Program Files\Tesseract-OCR\tesseract.exe
echo If it is installed elsewhere, set TESSERACT_CMD to its full exe path.
echo Then run START.bat.
pause
exit /b 1
:ready
echo.
echo Setup complete. Open START.bat.
pause
exit /b 0
:fail
echo.
echo Setup failed. Install Python 3.13 (including pip and Tkinter), then retry.
pause
exit /b 1
