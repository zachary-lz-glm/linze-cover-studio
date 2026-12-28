@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not defined LINZE_HOME set "LINZE_HOME=%USERPROFILE%\.linze-cover-studio"
set "ROOT=%LINZE_HOME%\v4"
set "UV_CACHE_DIR=%ROOT%\uv-cache"
set "UV_PYTHON_INSTALL_DIR=%ROOT%\python"
set "UV_NO_CONFIG=1"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
for %%i in (LINZE_RUNTIME LINZE_CHECKPOINTS LINZE_FACE_MODEL LINZE_FFMPEG_DIR PYTHONPATH PYTHONHOME VIRTUAL_ENV CONDA_PREFIX UV_PYTHON UV_PYTHON_INSTALL_MIRROR UV_PYTHON_DOWNLOADS_JSON_URL UV_INSECURE_HOST) do set "%%i="
if not "%PROCESSOR_ARCHITECTURE%"=="AMD64" (echo Please use a Windows x64 system. & exit /b 2)
echo Linze Cover Studio   1/4   Preparing the private runtime
set "WHEEL=%ROOT%\cache\uv.whl"
if not exist "%ROOT%\cache" mkdir "%ROOT%\cache"
for %%i in (%*) do if /I "%%~i"=="--offline" set "UV_OFFLINE=1"
powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $hash='3efae0a910a25e18732f38ac1ef7b02e23f47b7fe67735039921fceff01d518c'; $url='https://files.pythonhosted.org/packages/69/1b/f40b1ad51226c2ae8707aa124f3b31f9b176a00482048dadd42d9b953d1e/uv-0.12.13-py3-none-win_amd64.whl'; $file=$env:WHEEL; if(!(Test-Path -LiteralPath $file) -or (Get-FileHash -LiteralPath $file).Hash -ne $hash) { if ($env:UV_OFFLINE) { throw 'Offline installer cache missing' }; $ProgressPreference='SilentlyContinue'; Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $file }; if ((Get-FileHash -LiteralPath $file).Hash -ne $hash) { throw 'uv integrity mismatch' }; Add-Type -AssemblyName System.IO.Compression.FileSystem; $zip=[IO.Compression.ZipFile]::OpenRead($file); try { [IO.Compression.ZipFileExtensions]::ExtractToFile($zip.GetEntry('uv-0.12.13.data/scripts/uv.exe'),(Join-Path $env:ROOT 'uv.exe'),$true) } finally { $zip.Dispose() }"
if errorlevel 1 goto fail
"%ROOT%\uv.exe" python install --no-bin --no-registry 3.12.14 3.11.16
if errorlevel 1 goto fail
"%UV_PYTHON_INSTALL_DIR%\cpython-3.12.14-windows-x86_64-none\python.exe" -I -X utf8 -B "%~dp0install.py" %*
if errorlevel 1 goto fail
echo Ready. Open a new Codex chat and type $linze-cover-studio
if "%~1"=="" pause
exit /b 0
:fail
echo Installation did not finish. Retry using the same entry.
if "%~1"=="" pause
exit /b 1
