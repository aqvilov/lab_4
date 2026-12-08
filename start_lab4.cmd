@echo off
setlocal
cd /d "%~dp0"
if not exist ".env" copy ".env.example" ".env" >nul
docker compose up --build -d --wait --wait-timeout 220
if errorlevel 1 (
    pause
    exit /b 1
)
for /f "tokens=2 delims=:" %%P in ('docker compose port api 8000') do start "" "http://127.0.0.1:%%P/docs"
for /f "tokens=2 delims=:" %%P in ('docker compose port grafana 3000') do start "" "http://127.0.0.1:%%P/d/lab4-fastapi"
