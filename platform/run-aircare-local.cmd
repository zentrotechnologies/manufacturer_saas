@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "DATABASE_NAME=manufacturer_saas"
set "DATABASE_HOST=127.0.0.1"
set "DJANGO_DEBUG=1"
set "DJANGO_SETTINGS_MODULE=manufacturer_erp.settings"
echo Aircare local testing on http://localhost:8000/m/aircare/login/
echo Database: %DATABASE_NAME%
"venv\Scripts\python.exe" manage.py runserver 127.0.0.1:8000 --noreload
