@echo off
cd /d "%~dp0"
C:\Python27\python.exe run_module_build.py
exit /b %errorlevel%
pause