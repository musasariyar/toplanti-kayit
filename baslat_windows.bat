@echo off
chcp 65001 >nul
rem Toplanti kaydi - Windows baslatici. Bu pencere acik kaldigi surece arayuz calisir.
rem Tasinabilir paketin icindeyse (..\python, ..\ffmpeg) onlari kullanir; degilse .venv kurar.
cd /d "%~dp0"
if exist "%~dp0..\ffmpeg\ffmpeg.exe" set "PATH=%~dp0..\ffmpeg;%PATH%"
set "PY=%~dp0..\python\python.exe"
if exist "%PY%" goto calistir

set "PY=%~dp0.venv\Scripts\python.exe"
if exist "%PY%" goto gpu
echo Ilk calistirma: Python ortami kuruluyor (birkac dakika)...
py -3 -m venv .venv 2>nul || python -m venv .venv
if not exist "%PY%" (
  echo Python bulunamadi. python.org'dan Python 3.11+ kur, "Add to PATH" kutusunu isaretle.
  pause & exit /b 1
)
"%PY%" -m pip install --upgrade pip >nul
"%PY%" -m pip install -r requirements-windows.txt || (echo Paket kurulumu basarisiz. & pause & exit /b 1)

:gpu
rem NVIDIA kart varsa CUDA kutuphanelerini bir kez kur
if exist ".venv\gpu_kurulu" goto ffmpeg
nvidia-smi >nul 2>&1 || goto ffmpeg
echo NVIDIA kart bulundu, CUDA kutuphaneleri kuruluyor...
"%PY%" -m pip install -r requirements-gpu.txt && echo ok> ".venv\gpu_kurulu"

:ffmpeg
where ffmpeg >nul 2>&1 || echo UYARI: ffmpeg bulunamadi, ekran kareleri alinamaz. Kurulum: winget install Gyan.FFmpeg

:calistir
echo Toplanti kaydi arayuzu aciliyor: http://127.0.0.1:8765
echo Kapatmak icin bu pencereyi kapat.
"%PY%" kayit_web.py
pause
