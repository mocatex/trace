@echo off
rem Windows: double-click to start TRACE. What happens: launcher\start.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0launcher\start.ps1"
if errorlevel 1 pause
