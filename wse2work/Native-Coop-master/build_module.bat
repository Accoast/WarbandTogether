@echo off
cd /d "%~dp0"
rem Python 2.7: PYTHON27 if set, else the usual install, else python on PATH.
if not defined PYTHON27 if exist "C:\Python27\python.exe" set "PYTHON27=C:\Python27\python.exe"
if not defined PYTHON27 set "PYTHON27=python"
"%PYTHON27%" run_module_build.py
exit /b %errorlevel%
