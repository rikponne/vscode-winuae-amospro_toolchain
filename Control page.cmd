@echo off
rem Double-click this to open the control page. It stops by itself some minutes after you close the page.
cd /d "%~dp0"
start "" pythonw amiga.py page
