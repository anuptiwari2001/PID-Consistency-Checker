@echo off
rem Builds dist\PIDReviewer.exe. Run from anywhere; needs Python 3.10+ on PATH.
cd /d "%~dp0.."
python -m venv .venv-build || goto :error
call .venv-build\Scripts\activate.bat
python -m pip install . pyinstaller || goto :error
pyinstaller --noconfirm --onefile --name PIDReviewer --collect-data pid_reviewer --collect-submodules uvicorn packaging\launcher.py || goto :error
echo.
echo Built dist\PIDReviewer.exe
pause
exit /b 0
:error
echo Build failed. See the messages above.
pause
exit /b 1
