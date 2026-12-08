@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python не найден. Установите Python 3.11 или новее с python.org и поставьте галочку "Add python.exe to PATH".
  pause
  exit /b 1
)
if not exist ".venv" (
  echo Первый запуск: создаю окружение и ставлю зависимости, это займёт пару минут...
  py -m venv .venv
)
call ".venv\Scripts\activate.bat"
python -m pip install -q -r requirements.txt
start "" cmd /c "timeout /t 4 >nul & start http://localhost:8000"
python -m uvicorn app.main:app --port 8000
pause
