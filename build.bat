@echo off
setlocal
cd /d "%~dp0"

"%~dp0.venv\Scripts\python" -m PyInstaller --noconfirm --clean --onefile --windowed --name YTDownloader --icon assets\icon.ico --collect-all customtkinter --collect-all imageio_ffmpeg --collect-submodules yt_dlp main.py
if errorlevel 1 (
    echo.
    echo Falha ao gerar o executavel.
    exit /b 1
)

echo.
echo Executavel gerado em: %~dp0dist\YTDownloader.exe
endlocal
