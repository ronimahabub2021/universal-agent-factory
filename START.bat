@echo off
title Universal Agent Factory
cd /d %~dp0
where py >nul 2>nul && (py -3 app\server.py) || (python app\server.py)
pause
