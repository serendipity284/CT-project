@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
set GEMINI_TEST_DELAY=4
echo Dang chay test Gemini that... (khoang 8-10 phut, cua so tu dong khi xong)
.venv\Scripts\python -m pytest -v -m gemini tests\test_chat_gemini_live.py tests\test_user_like_gemini_live.py -rs -p no:cacheprovider > test_results_gemini.txt 2>&1
.venv\Scripts\python -m pytest -q tests -m "not gemini" -p no:cacheprovider > test_results_offline.txt 2>&1
echo XONG > test_results_done.txt
