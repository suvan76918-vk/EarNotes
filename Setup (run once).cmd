@echo off
rem Installs EarNotes' parts on this laptop. Needs internet.
where uv >nul 2>nul
if errorlevel 1 (
  echo The free tool "uv" is needed first. Run this, then open Setup again:
  echo   winget install astral-sh.uv
  pause
  exit /b 1
)
set "ENV=%LOCALAPPDATA%\EarNotes\venv"
if not exist "%ENV%\Scripts\python.exe" uv venv --python 3.13 "%ENV%" || goto failed
uv pip install --upgrade-package yt-dlp --upgrade-package yt-dlp-ejs --python "%ENV%\Scripts\python.exe" -r "%~dp0requirements.txt" || goto failed
echo Downloading the private speech and summary models, about 1.7 GB. This happens once.
set HF_HUB_DISABLE_SYMLINKS_WARNING=1
pushd "%~dp0"
"%ENV%\Scripts\python.exe" -B -c "import summarize, transcribe; from faster_whisper.utils import download_model; from huggingface_hub import snapshot_download; download_model(transcribe.LOCAL_MODEL); snapshot_download(summarize.LOCAL_MODEL, revision=summarize.LOCAL_REVISION)" || goto failed
popd
echo.
echo Done. Open EarNotes.cmd to start.
pause
exit /b 0
:failed
echo.
echo Setup did not finish. Check the internet connection and try again.
pause
exit /b 1
