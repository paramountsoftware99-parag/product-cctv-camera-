#!/usr/bin/env bash
# Stops StockSense AI. Your data is kept (it lives in Docker volumes).
cd "$(dirname "$0")" || exit 1
docker compose stop && printf '\nStockSense AI stopped. Your data is kept. Start it again with START-STOCKSENSE.\n'
printf '\nPress Enter to close this window.'; read -r _
