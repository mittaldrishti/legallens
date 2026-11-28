@echo off
cd /d %~dp0
if not exist .venv py -m venv .venv
call .venv\Scripts\activate.bat
pip install -q --no-cache-dir -r requirements.txt
if "%EXTRA%"=="1" pip install -q --no-cache-dir -r requirements-extra.txt
if "%ML%"=="1" pip install -q --no-cache-dir -r requirements-ml.txt
if not exist .env copy .env.example .env
python server.py
