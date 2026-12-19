@echo off
rem Stops StockSense AI. Your data is kept (it lives in Docker volumes).
cd /d "%~dp0"
docker compose stop
echo.
echo StockSense AI stopped. Your data is kept. Start it again with START-STOCKSENSE.
pause
