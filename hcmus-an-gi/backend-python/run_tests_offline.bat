@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
.venv\Scripts\python -m pytest -q tests -m "not gemini" -p no:cacheprovider > test_results_offline.txt 2>&1
echo XONG > test_results_done.txt
