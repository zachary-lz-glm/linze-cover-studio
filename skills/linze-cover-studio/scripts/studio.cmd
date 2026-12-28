@echo off
setlocal
if not defined LINZE_HOME set "LINZE_HOME=%USERPROFILE%\.linze-cover-studio"
if not defined LINZE_RUNTIME set "LINZE_RUNTIME=%LINZE_HOME%\v4"
"%LINZE_RUNTIME%\core\Scripts\python.exe" -E -s -X utf8 -B "%~dp0studio.py" %*
exit /b %errorlevel%
