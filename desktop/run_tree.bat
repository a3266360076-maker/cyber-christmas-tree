@echo off
rem Cyber Christmas Tree (desktop, pygame + numpy)
rem Double-click to launch fullscreen. Extra arguments are passed through,
rem e.g.  run_tree.bat --windowed   or   run_tree.bat --no-camera
cd /d "%~dp0"
where python >nul 2>nul
if %errorlevel%==0 (
  python "%~dp0christmas_tree_pro.py" %*
) else (
  py -3 "%~dp0christmas_tree_pro.py" %*
)
if errorlevel 1 pause
